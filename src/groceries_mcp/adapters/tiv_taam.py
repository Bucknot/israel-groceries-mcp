"""Tiv Taam Online adapter built on a reusable Spingo / Retail-Innovations v2 base class.

Note: Multiple Israeli supermarket chains (Tiv Taam, Victory, Carrefour/Mega, etc.) share the
Spingo v2 JSON API pattern (`/v2/retailers/{retailer_id}/branches/{branch_id}/products`), so
subclassing `SpingoRetailProvider` makes adding new chains trivial.
"""

from __future__ import annotations

import json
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


class SpingoRetailProvider(GroceryProvider):
    """Reusable adapter for Israeli supermarkets powered by the Spingo / Retail-Innovations v2 API."""

    base_url: str
    retailer_id: int
    default_branch_id: int

    capabilities = ChainCapabilities(
        catalog_api=True,
        barcode_lookup=True,
        cart_api=True,
        cart_read_api=False,
        browser_manifest=True,
        notes=(
            "Public Spingo v2 catalog API works without login (default branch). "
            "Cart sync uses authenticated session Cookie/Authorization or zero-search browser manifest."
        ),
    )

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        self._cfg = config
        self._sessions = sessions

    def _branch_id(self) -> int:
        sess = self._sessions.load(self.chain_id.value) or {}
        try:
            return int(sess.get("branch_id") or self.default_branch_id)
        except (TypeError, ValueError):
            return self.default_branch_id

    def _public_headers(self) -> dict[str, str]:
        return {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": f"{self.base_url}/",
        }

    def _auth_headers(self) -> dict[str, str] | None:
        sess = self._sessions.load(self.chain_id.value)
        if not sess:
            return None
        cookie = str(sess.get("cookie") or "").strip()
        auth_token = str(sess.get("auth_token") or "").strip()
        if not cookie and not auth_token:
            return None
        h = self._public_headers()
        h["Content-Type"] = "application/json"
        if cookie:
            h["Cookie"] = cookie
        if auth_token:
            h["Authorization"] = auth_token if auth_token.lower().startswith("bearer ") else f"Bearer {auth_token}"
        return h

    async def status(self) -> ChainStatus:
        branch_id = self._branch_id()
        auth = self._auth_headers()
        if not auth:
            return ChainStatus(
                chain=self.chain_id,
                display_name=self.display_name,
                authenticated=False,
                store_context=f"retailer={self.retailer_id}, branch={branch_id}",
                capabilities=self.capabilities,
                auth_hint=(
                    f"Live {self.display_name} catalog search is ready (branch {branch_id}). "
                    f"For direct cart API sync, call grocery_auth(chain='{self.chain_id.value}', "
                    "action='set_session', params={'cookie': '<Cookie>', 'auth_token': '<optional>', 'branch_id': 926})."
                ),
            )
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=True,
            store_context=f"retailer={self.retailer_id}, branch={branch_id}",
            capabilities=self.capabilities,
        )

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
        search_terms: list[str] = []
        for t in [barcode, norm_q, singular_q]:
            if t and t.strip() and t.strip() not in search_terms:
                search_terms.append(t.strip())
        if not search_terms:
            return []

        branch_id = self._branch_id()
        filters = quote(json.dumps({"must": {"exists": ["branch.regularPrice"]}}, separators=(",", ":")))
        best_by_sku: dict[str, ProductMatch] = {}

        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            for term in search_terms:
                try:
                    url = (
                        f"{self.base_url}/v2/retailers/{self.retailer_id}/branches/{branch_id}/products"
                        f"?filters={filters}&from=0&size={max(limit * 3, 15)}&query={quote(term)}"
                    )
                    resp = await client.get(url, headers=self._public_headers())
                    if resp.status_code != 200:
                        continue
                    rows = resp.json().get("products") or []
                    if not rows:
                        continue
                    for item in rows:
                        branch_info = item.get("branch") or {}
                        sale_price = branch_info.get("salePrice")
                        reg_price = branch_info.get("regularPrice")
                        raw_price = sale_price if isinstance(sale_price, (int, float)) and sale_price > 0 else reg_price
                        if raw_price is None:
                            continue
                        try:
                            price = float(raw_price)
                        except (TypeError, ValueError):
                            continue
                        if price <= 0:
                            continue
                        sku = str(item.get("id") or "").strip()
                        if not sku:
                            continue
                        name = sanitize_text(item.get("localName") or item.get("name"), 120)
                        if not name:
                            continue
                        bc = str(item.get("barcode") or "").strip() or None
                        brand_obj = item.get("brand")
                        if isinstance(brand_obj, dict):
                            names_map = brand_obj.get("names")
                            raw_brand = (
                                (names_map.get("1") or next(iter(names_map.values()), None))
                                if isinstance(names_map, dict)
                                else None
                            ) or brand_obj.get("name")
                            brand = sanitize_text(raw_brand, 60) or None
                        else:
                            brand = sanitize_text(brand_obj, 60) or None
                        is_weighted = bool(item.get("isWeighable") or item.get("isWeighted"))
                        selling_method = "weight" if is_weighted else "unit"
                        available = not bool(branch_info.get("isOutOfStock", False))
                        is_exact_bc = barcodes_equal(barcode, bc)
                        uom_obj = item.get("unitOfMeasure") if isinstance(item.get("unitOfMeasure"), dict) else {}
                        uom_name = uom_obj.get("defaultName") or (uom_obj.get("names") or {}).get("1")
                        up_nis, up_base, pack_base, ppu_label = compute_unit_price(
                            round(price, 2),
                            name=name,
                            weight_value=item.get("weight"),
                            weight_uom=uom_name,
                            selling_method=selling_method,
                        )
                        score = score_product_match(
                            query or term,
                            name,
                            brand=brand,
                            preferred_brand=preferred_brand,
                            exact_barcode=is_exact_bc,
                            selling_method=selling_method,
                        )
                        match = ProductMatch(
                            chain=self.chain_id,
                            sku=sku,
                            name=name,
                            price_nis=round(price, 2),
                            barcode=bc,
                            brand=brand,
                            price_per_unit=ppu_label,
                            unit_price_nis=up_nis,
                            unit_price_base=up_base,
                            pack_size_base=pack_base,
                            selling_method=selling_method,
                            available=available,
                            product_url=f"{self.base_url}/product/{sku}",
                            match_score=score,
                            extra={"regularPrice": reg_price, "salePrice": sale_price},
                        )
                        prev = best_by_sku.get(sku)
                        if prev is None or match.match_score > prev.match_score:
                            best_by_sku[sku] = match
                    if barcode and any(m.match_score >= 99.0 for m in best_by_sku.values()):
                        break
                except Exception:
                    continue
        if not best_by_sku:
            return []
        return sort_product_matches(list(best_by_sku.values()))[:limit]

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
            name = sanitize_text(req.name or req.query or sku, 100)
            unit_price = 0.0
            product_url = f"{self.base_url}/product/{sku}" if sku else self.base_url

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
        cart_url = f"{self.base_url}/cart"
        checkout_url = f"{self.base_url}/checkout"
        warnings: list[str] = []

        auth = self._auth_headers()
        if auth and lines:
            branch_id = self._branch_id()
            api_url = f"{self.base_url}/v2/retailers/{self.retailer_id}/branches/{branch_id}/carts/items"
            payload = [
                {"productId": int(ln.sku) if ln.sku.isdigit() else ln.sku, "quantity": ln.quantity}
                for ln in lines
            ]
            try:
                async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
                    resp = await client.post(api_url, json={"items": payload}, headers=auth)
                    if resp.status_code in (200, 201):
                        for ln in lines:
                            ln.status = "added"
                        return CartFillResult(
                            chain=self.chain_id,
                            display_name=self.display_name,
                            mode="api_synced",
                            synced_to_store=True,
                            lines=lines,
                            failed_items=failed,
                            estimated_subtotal_nis=subtotal,
                            checkout_url=checkout_url,
                            cart_url=cart_url,
                            browser_handoff_steps=[
                                f"Open {cart_url} to review the live cart, pick delivery slot, and pay."
                            ],
                        )
                    warnings.append(
                        f"{self.display_name} cart API returned HTTP {resp.status_code}; returning direct product URLs."
                    )
            except Exception as exc:
                warnings.append(f"{self.display_name} cart API error ({str(exc)[:100]}); using browser manifest.")
        else:
            warnings.append(
                f"{self.display_name} session not configured. Use the direct product URLs below (zero search needed)."
            )

        steps = [
            f"Ensure logged into {self.base_url} (branch {self._branch_id()}) in browser.",
            *[f"Open {ln.product_url} and add qty {ln.quantity:g} ({ln.name})" for ln in lines],
            f"Open {cart_url} and STOP before payment.",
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

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "set_session":
            cookie = str(params.get("cookie") or "").strip()
            auth_token = str(params.get("auth_token") or "").strip()
            branch_id = int(params.get("branch_id") or self.default_branch_id)
            if not cookie and not auth_token:
                return {"chain": self.chain_id.value, "ok": False, "message": "cookie or auth_token is required."}
            self._sessions.save(
                self.chain_id.value,
                {"cookie": cookie, "auth_token": auth_token, "branch_id": branch_id},
            )
            return {
                "chain": self.chain_id.value,
                "ok": True,
                "message": f"{self.display_name} session saved (branch={branch_id}, 0600 permissions).",
            }
        if action == "clear":
            cleared = self._sessions.clear(self.chain_id.value)
            return {"chain": self.chain_id.value, "ok": True, "cleared": cleared}
        return await super().auth_action(action, params)


class TivTaamProvider(SpingoRetailProvider):
    chain_id = ChainId.TIV_TAAM
    display_name = "טיב טעם בקליק"
    base_url = "https://www.tivtaam.co.il"
    retailer_id = 1062
    default_branch_id = 924  # Central Israel online hub

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        super().__init__(config, sessions)
        self.retailer_id = config.tiv_taam_retailer_id
        self.default_branch_id = config.tiv_taam_branch_id


class FreshmarketProvider(SpingoRetailProvider):
    chain_id = ChainId.FRESHMARKET
    display_name = "פרשמרקט"
    base_url = "https://www.freshmarket.co.il"
    retailer_id = 1522
    default_branch_id = 2792

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        super().__init__(config, sessions)
        self.retailer_id = config.freshmarket_retailer_id
        self.default_branch_id = config.freshmarket_branch_id


class SuperYudaProvider(SpingoRetailProvider):
    chain_id = ChainId.SUPER_YUDA
    display_name = "סופר יודה"
    base_url = "https://www.yuda.co.il"
    retailer_id = 1492
    default_branch_id = 2480  # Tel Aviv Einstein branch

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        super().__init__(config, sessions)
        self.retailer_id = config.super_yuda_retailer_id
        self.default_branch_id = config.super_yuda_branch_id
