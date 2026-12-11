"""Yohananof Online adapter (Magento 2 GraphQL catalog + optional authenticated GraphQL cart)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from ..config import GroceriesConfig
from ..models import (
    CartFillResult,
    CartItemRequest,
    CartLine,
    ChainCapabilities,
    ChainId,
    ChainStatus,
    ProductMatch,
)
from ..security import SessionStore, sanitize_text
from .base import (
    DEFAULT_UA,
    GroceryProvider,
    barcodes_equal,
    compute_unit_price,
    normalize_search_query,
    produce_singular_query,
    score_product_match,
    sort_product_matches,
)

# NOTE: Always use apex https://yochananof.co.il (www.yochananof.co.il has a TLS cert mismatch).
BASE_URL = "https://yochananof.co.il"
GRAPHQL_URL = "https://api.yochananof.co.il/graphql"

_PRODUCT_FIELDS = """
    id
    sku
    name
    url_key
    stock_status
    brand
    item_unit
    baseprice_reference_price
    baseprice_reference_unit
    baseprice_reference_amount
    price_range {
      minimum_price {
        regular_price { value }
        final_price { value }
      }
    }
"""

_SEARCH_QUERY = f"""
query SearchProducts($search: String!, $pageSize: Int!) {{
  products(search: $search, pageSize: $pageSize) {{
    items {{{_PRODUCT_FIELDS}}}
  }}
}}
"""

_SKU_QUERY = f"""
query ProductBySku($sku: String!) {{
  products(filter: {{ sku: {{ eq: $sku }} }}) {{
    items {{{_PRODUCT_FIELDS}}}
  }}
}}
"""

_CUSTOMER_CART_QUERY = """
query {
  customerCart {
    id
    total_quantity
    prices {
      grand_total { value currency }
    }
    items {
      id
      quantity
      product { sku name }
      prices {
        price { value }
        row_total { value }
      }
    }
  }
}
"""

_ADD_PRODUCTS_MUTATION = """
mutation AddProductsToCart($cartId: String!, $cartItems: [CartItemInput!]!) {
  addProductsToCart(cartId: $cartId, cartItems: $cartItems) {
    cart {
      id
      total_quantity
      prices {
        grand_total { value }
      }
    }
    user_errors {
      code
      message
    }
  }
}
"""


class YochananofProvider(GroceryProvider):
    chain_id = ChainId.YOCHANANOF
    display_name = "יוחננוף אונליין"
    capabilities = ChainCapabilities(
        catalog_api=True,
        barcode_lookup=True,
        cart_api=True,
        cart_read_api=True,
        browser_manifest=True,
        notes=(
            "Public Yohananof Magento 2 GraphQL catalog API works without login (exact GS1 barcode lookup via sku). "
            "Cart sync uses authenticated Magento customer Bearer token or browser handoff manifest."
        ),
    )

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        self._cfg = config
        self._sessions = sessions

    def _public_headers(self) -> dict[str, str]:
        return {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": BASE_URL,
            "Referer": f"{BASE_URL}/",
        }

    def _auth_session(self) -> dict[str, Any] | None:
        sess = self._sessions.load(self.chain_id.value)
        if not sess:
            return None
        token = str(sess.get("auth_token") or "").strip()
        cart_id = str(sess.get("cart_id") or "").strip()
        if not token and not cart_id:
            return None
        return {"auth_token": token, "cart_id": cart_id}

    def _auth_headers(self, token: str) -> dict[str, str]:
        h = self._public_headers()
        if token:
            h["Authorization"] = token if token.lower().startswith("bearer ") else f"Bearer {token}"
        return h

    async def status(self) -> ChainStatus:
        auth = self._auth_session()
        if not auth:
            return ChainStatus(
                chain=self.chain_id,
                display_name=self.display_name,
                authenticated=False,
                store_context="Magento 2 GraphQL catalog",
                capabilities=self.capabilities,
                auth_hint=(
                    "Live Yohananof catalog search and barcode lookup are ready without login. "
                    "For direct GraphQL cart sync, call grocery_auth(chain='yochananof', action='set_session', "
                    "params={'auth_token': '<Bearer token>', 'cart_id': '<optional>'})."
                ),
            )
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=True,
            store_context=f"cart_id={auth['cart_id'] or 'customerCart'}",
            capabilities=self.capabilities,
        )

    def _parse_items(
        self,
        items: list[dict[str, Any]],
        *,
        query: str,
        barcode: str | None,
        preferred_brand: str | None,
    ) -> list[ProductMatch]:
        matches: list[ProductMatch] = []
        bc_clean = barcode.strip() if barcode else None

        for item in items:
            sku = str(item.get("sku") or "").strip()
            if not sku:
                continue
            name = sanitize_text(item.get("name"), 120)
            if not name:
                continue

            min_price = ((item.get("price_range") or {}).get("minimum_price") or {})
            final_val = (min_price.get("final_price") or {}).get("value")
            reg_val = (min_price.get("regular_price") or {}).get("value")
            raw_price = final_val if final_val is not None else reg_val
            if raw_price is None:
                continue
            try:
                price = float(raw_price)
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue

            raw_brand = sanitize_text(item.get("brand"), 60)
            brand = None if (not raw_brand or raw_brand == "ללא מיתוג") else raw_brand

            item_unit = str(item.get("item_unit") or "").strip()
            is_weight = ("ק״ג" in item_unit) or ('ק"ג' in item_unit) or ("קג" in item_unit)
            selling_method = "weight" if is_weight else "unit"

            available = str(item.get("stock_status") or "IN_STOCK").upper() == "IN_STOCK"

            bc = sku if (sku.isdigit() and len(sku) >= 8) else None
            is_exact_bc = barcodes_equal(bc_clean, sku) or barcodes_equal(bc_clean, bc)

            price_per_unit: str | None = None
            ref_unit = sanitize_text(item.get("baseprice_reference_unit"), 20)
            ref_amt = item.get("baseprice_reference_amount")
            ref_price = item.get("baseprice_reference_price")
            try:
                if ref_price and float(ref_price) > 0 and ref_unit:
                    amt_txt = f"{ref_amt:g} " if isinstance(ref_amt, (int, float)) and ref_amt != 1 else ""
                    price_per_unit = f"₪{float(ref_price):.2f} ל-{amt_txt}{ref_unit}"
            except (TypeError, ValueError):
                price_per_unit = None

            up_nis, up_base, pack_base, ppu_label = compute_unit_price(
                round(price, 2),
                name=name,
                selling_method=selling_method,
            )
            # If product name had no pack size, derive unit_price_nis from Magento baseprice_reference_*
            if up_nis is None and ref_price and ref_unit:
                try:
                    rp = float(ref_price)
                    ra = float(ref_amt) if isinstance(ref_amt, (int, float)) and float(ref_amt) > 0 else 1.0
                    ru = ref_unit.lower()
                    if rp > 0:
                        if any(k in ru for k in ("ק\"ג", "ק״ג", "קג", "kg")):
                            up_nis = round((rp / ra) / 10.0, 2)
                            up_base = "100g"
                            pack_base = round((price / (up_nis / 100.0)), 2) if up_nis > 0 else None
                        elif any(k in ru for k in ("גרם", "גר", "g")):
                            up_nis = round((rp / ra) * 100.0, 2) if ra != 100.0 else round(rp, 2)
                            up_base = "100g"
                            pack_base = round((price / (up_nis / 100.0)), 2) if up_nis > 0 else None
                        elif any(k in ru for k in ("ליטר", "לי", "l")) and "מל" not in ru and "מ\"ל" not in ru:
                            up_nis = round((rp / ra) / 10.0, 2)
                            up_base = "100ml"
                            pack_base = round((price / (up_nis / 100.0)), 2) if up_nis > 0 else None
                        elif any(k in ru for k in ("מ\"ל", "מ״ל", "מל", "ml")):
                            up_nis = round((rp / ra) * 100.0, 2) if ra != 100.0 else round(rp, 2)
                            up_base = "100ml"
                            pack_base = round((price / (up_nis / 100.0)), 2) if up_nis > 0 else None
                except (TypeError, ValueError, ZeroDivisionError):
                    pass

            product_url = f"{BASE_URL}/search?q={quote(sku)}"

            score = score_product_match(
                query,
                name,
                brand=brand,
                preferred_brand=preferred_brand,
                exact_barcode=is_exact_bc,
                selling_method=selling_method,
            )

            matches.append(
                ProductMatch(
                    chain=self.chain_id,
                    sku=sku,
                    name=name,
                    price_nis=round(price, 2),
                    barcode=bc,
                    brand=brand,
                    price_per_unit=ppu_label or price_per_unit,
                    unit_price_nis=up_nis,
                    unit_price_base=up_base,
                    pack_size_base=pack_base,
                    selling_method=selling_method,
                    available=available,
                    product_url=product_url,
                    match_score=score,
                    extra={"regular_price": reg_val, "url_key": item.get("url_key")},
                )
            )
        return matches

    async def search_products(
        self,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        norm_q = normalize_search_query(query)
        singular_q = produce_singular_query(norm_q)
        page_size = max(limit * 4, 15)
        best_by_sku: dict[str, ProductMatch] = {}

        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            # 1. Exact barcode/SKU lookup first if barcode provided
            if barcode and barcode.strip():
                try:
                    resp = await client.post(
                        GRAPHQL_URL,
                        json={"query": _SKU_QUERY, "variables": {"sku": barcode.strip()}},
                        headers=self._public_headers(),
                    )
                    if resp.status_code == 200:
                        items = ((resp.json().get("data") or {}).get("products") or {}).get("items") or []
                        for m in self._parse_items(
                            items,
                            query=query or barcode,
                            barcode=barcode,
                            preferred_brand=preferred_brand,
                        ):
                            best_by_sku[m.sku] = m
                        if best_by_sku:
                            return sort_product_matches(list(best_by_sku.values()))[:limit]
                except Exception:
                    pass

            # 2. Text search (plus singular produce fallback)
            terms: list[str] = []
            for cand in [norm_q, singular_q]:
                if cand and cand.strip() and cand.strip() not in terms:
                    terms.append(cand.strip())

            for term in terms:
                try:
                    resp = await client.post(
                        GRAPHQL_URL,
                        json={"query": _SEARCH_QUERY, "variables": {"search": term, "pageSize": page_size}},
                        headers=self._public_headers(),
                    )
                    if resp.status_code != 200:
                        continue
                    items = ((resp.json().get("data") or {}).get("products") or {}).get("items") or []
                    if not items:
                        continue
                    for m in self._parse_items(
                        items,
                        query=query or term,
                        barcode=barcode,
                        preferred_brand=preferred_brand,
                    ):
                        prev = best_by_sku.get(m.sku)
                        if prev is None or m.match_score > prev.match_score:
                            best_by_sku[m.sku] = m
                except Exception:
                    continue

        if not best_by_sku:
            return []
        return sort_product_matches(list(best_by_sku.values()))[:limit]

    async def _resolve_cart_id(self, client: httpx.AsyncClient, auth: dict[str, str]) -> str | None:
        if auth.get("cart_id"):
            return auth["cart_id"]
        if not auth.get("auth_token"):
            return None
        resp = await client.post(
            GRAPHQL_URL,
            json={"query": _CUSTOMER_CART_QUERY},
            headers=self._auth_headers(auth["auth_token"]),
        )
        if resp.status_code != 200:
            return None
        cart = (resp.json().get("data") or {}).get("customerCart") or {}
        cid = str(cart.get("id") or "").strip()
        return cid or None

    async def fill_cart(
        self,
        items: list[CartItemRequest],
        *,
        mode: str = "merge",
    ) -> CartFillResult:
        lines: list[CartLine] = []
        failed: list[str] = []

        for req in items:
            sku = (req.sku or "").strip()
            name = sanitize_text(req.name or req.query or sku, 120)
            unit_price = 0.0
            product_url = f"{BASE_URL}/search?q={quote(sku or name)}"

            if not sku and req.query:
                found = await self.search_products(req.query, limit=1)
                if found:
                    top = found[0]
                    sku = top.sku
                    name = top.name
                    unit_price = top.price_nis
                    product_url = top.product_url or product_url
                else:
                    failed.append(req.query)
                    continue
            elif not sku:
                failed.append(name or "unknown_item")
                continue

            lines.append(
                CartLine(
                    sku=sku,
                    name=name,
                    quantity=req.quantity,
                    unit_price_nis=unit_price,
                    line_total_nis=round(unit_price * req.quantity, 2),
                    product_url=product_url,
                    status="planned",
                )
            )

        subtotal = round(sum(ln.line_total_nis for ln in lines), 2)
        cart_url = f"{BASE_URL}/checkout"
        checkout_url = f"{BASE_URL}/checkout"
        warnings: list[str] = []

        auth = self._auth_session()
        if auth and lines:
            try:
                async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
                    cart_id = await self._resolve_cart_id(client, auth)
                    if cart_id:
                        cart_items = [{"sku": ln.sku, "quantity": ln.quantity} for ln in lines]
                        resp = await client.post(
                            GRAPHQL_URL,
                            json={
                                "query": _ADD_PRODUCTS_MUTATION,
                                "variables": {"cartId": cart_id, "cartItems": cart_items},
                            },
                            headers=self._auth_headers(auth["auth_token"]),
                        )
                        if resp.status_code == 200:
                            body = resp.json()
                            res = (body.get("data") or {}).get("addProductsToCart") or {}
                            user_errors = res.get("user_errors") or []
                            if not body.get("errors") and not user_errors:
                                for ln in lines:
                                    ln.status = "added"
                                grand = (((res.get("cart") or {}).get("prices") or {}).get("grand_total") or {}).get("value")
                                return CartFillResult(
                                    chain=self.chain_id,
                                    display_name=self.display_name,
                                    mode="api_synced",
                                    synced_to_store=True,
                                    lines=lines,
                                    failed_items=failed,
                                    estimated_subtotal_nis=round(float(grand), 2) if grand else subtotal,
                                    checkout_url=checkout_url,
                                    cart_url=cart_url,
                                    browser_handoff_steps=[
                                        f"Open {checkout_url} to review the live cart, pick delivery slot, and pay."
                                    ],
                                )
                            err_msgs = "; ".join(
                                sanitize_text(e.get("message"), 120) for e in (user_errors or body.get("errors") or [])
                            )
                            warnings.append(f"Yohananof GraphQL cart error ({err_msgs}); returning browser manifest.")
                        else:
                            warnings.append(
                                f"Yohananof GraphQL returned HTTP {resp.status_code}; returning browser manifest."
                            )
                    else:
                        warnings.append("Could not resolve Yohananof cart_id; returning browser manifest.")
            except Exception as exc:
                warnings.append(f"Yohananof cart API error ({str(exc)[:100]}); using browser manifest.")
        else:
            warnings.append(
                "Yohananof session not configured. Use the direct SKU search URLs below or set auth_token via grocery_auth."
            )

        steps = [
            f"Ensure logged into {BASE_URL} in browser.",
            *[f"Open {ln.product_url} and add qty {ln.quantity:g} ({ln.name})" for ln in lines],
            f"Open {checkout_url} and STOP before payment.",
        ]
        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="browser_handoff",
            synced_to_store=False,
            lines=lines,
            failed_items=failed,
            estimated_subtotal_nis=subtotal,
            checkout_url=checkout_url,
            cart_url=cart_url,
            browser_handoff_steps=steps,
            warnings=warnings,
        )

    async def get_cart(self) -> dict[str, Any]:
        auth = self._auth_session()
        if not auth or not auth.get("auth_token"):
            return {
                "chain": self.chain_id.value,
                "supported": True,
                "authenticated": False,
                "message": "Configure auth_token via grocery_auth(chain='yochananof', action='set_session', ...) to read live cart.",
            }
        try:
            async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
                resp = await client.post(
                    GRAPHQL_URL,
                    json={"query": _CUSTOMER_CART_QUERY},
                    headers=self._auth_headers(auth["auth_token"]),
                )
                if resp.status_code == 200:
                    cart = (resp.json().get("data") or {}).get("customerCart") or {}
                    return {
                        "chain": self.chain_id.value,
                        "supported": True,
                        "authenticated": True,
                        "cart_id": cart.get("id"),
                        "total_quantity": cart.get("total_quantity", 0),
                        "grand_total_nis": ((cart.get("prices") or {}).get("grand_total") or {}).get("value"),
                        "items": [
                            {
                                "sku": (it.get("product") or {}).get("sku"),
                                "name": sanitize_text((it.get("product") or {}).get("name"), 120),
                                "quantity": it.get("quantity"),
                                "row_total_nis": ((it.get("prices") or {}).get("row_total") or {}).get("value"),
                            }
                            for it in (cart.get("items") or [])
                        ],
                    }
                return {"chain": self.chain_id.value, "ok": False, "status_code": resp.status_code}
        except Exception as exc:
            return {"chain": self.chain_id.value, "ok": False, "error": str(exc)[:120]}

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "set_session":
            auth_token = str(params.get("auth_token") or "").strip()
            cart_id = str(params.get("cart_id") or "").strip()
            if not auth_token and not cart_id:
                return {
                    "chain": self.chain_id.value,
                    "ok": False,
                    "message": "auth_token or cart_id is required.",
                }
            self._sessions.save(
                self.chain_id.value,
                {"auth_token": auth_token, "cart_id": cart_id},
            )
            return {
                "chain": self.chain_id.value,
                "ok": True,
                "message": "Yohananof session saved (0600 permissions).",
            }
        if action == "clear":
            cleared = self._sessions.clear(self.chain_id.value)
            return {"chain": self.chain_id.value, "ok": True, "cleared": cleared}
        return await super().auth_action(action, params)
