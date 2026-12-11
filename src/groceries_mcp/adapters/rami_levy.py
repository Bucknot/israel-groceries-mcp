"""Rami Levy Online adapter: public /api/catalog + direct one-shot /api/v2/cart sync."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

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
    _PACK_SIZE_RE,
    barcodes_equal,
    compute_unit_price,
    normalize_search_query,
    produce_singular_query,
    score_product_match,
    sort_product_matches,
)

BASE_URL = "https://www.rami-levy.co.il"
CATALOG_URL = f"{BASE_URL}/api/catalog"
CART_URL = f"{BASE_URL}/api/v2/cart"
CHECKOUT_URL = f"{BASE_URL}/he/dashboard/checkout"
CART_PAGE_URL = f"{BASE_URL}/he/online/market"


class RamiLevyProvider(GroceryProvider):
    chain_id = ChainId.RAMI_LEVY
    display_name = "רמי לוי אונליין"
    capabilities = ChainCapabilities(
        catalog_api=True,
        barcode_lookup=True,
        cart_api=True,
        cart_read_api=True,
        browser_manifest=True,
        notes=(
            "Public /api/catalog works without login (returns internal SKU id + canonical barcode). "
            "Direct 1-request /api/v2/cart sync uses Bearer token + EcomToken + Cookie."
        ),
    )

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        self._cfg = config
        self._sessions = sessions

    def _store_id(self) -> str:
        sess = self._sessions.load(self.chain_id.value) or {}
        return str(sess.get("store") or self._cfg.rami_levy_store_id)

    def _public_headers(self) -> dict[str, str]:
        return {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "Origin": BASE_URL,
            "Referer": f"{BASE_URL}/he/online/market",
        }

    def _auth_headers(self) -> dict[str, str] | None:
        sess = self._sessions.load(self.chain_id.value)
        if not sess:
            return None
        api_key = str(sess.get("api_key") or "").strip()
        ecom_token = str(sess.get("ecom_token") or "").strip()
        cookie = str(sess.get("cookie") or "").strip()
        if not api_key or not ecom_token:
            return None
        auth_val = api_key if api_key.lower().startswith("bearer ") else f"Bearer {api_key}"
        h = self._public_headers()
        h["Authorization"] = auth_val
        h["EcomToken"] = ecom_token
        if cookie:
            h["Cookie"] = cookie
        return h

    async def status(self) -> ChainStatus:
        headers = self._auth_headers()
        store_id = self._store_id()
        if not headers:
            return ChainStatus(
                chain=self.chain_id,
                display_name=self.display_name,
                authenticated=False,
                store_context=f"store={store_id}",
                capabilities=self.capabilities,
                auth_hint=(
                    "Catalog search is ready. For direct 1-shot cart sync, call "
                    "grocery_auth(chain='rami_levy', action='set_session', "
                    "params={'api_key': '<Bearer>', 'ecom_token': '<EcomToken>', 'cookie': '<Cookie>', 'store': '331'})."
                ),
            )
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=True,
            store_context=f"store={store_id}",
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
        cleaned_query = normalize_search_query(query) if query else ""
        singular = produce_singular_query(cleaned_query) if cleaned_query else None
        # Build ordered unique search terms: exact barcode first (incl. 12-digit UPC-A when 11-digit given),
        # then singular produce (if applicable), then cleaned query
        search_terms: list[str] = []
        bc_candidates: list[str | None] = [barcode]
        if barcode and barcode.strip().isdigit() and len(barcode.strip()) == 11:
            bc_candidates.append("0" + barcode.strip())
        for t in [*bc_candidates, singular, cleaned_query]:
            if t and t.strip() and t.strip() not in search_terms:
                search_terms.append(t.strip())
        if not search_terms:
            return []

        store_id = self._store_id()
        by_sku: dict[str, ProductMatch] = {}
        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            for term in search_terms:
                try:
                    resp = await client.post(
                        CATALOG_URL,
                        json={"q": term, "store": store_id, "aggs": 1},
                        headers=self._public_headers(),
                    )
                    if resp.status_code != 200:
                        continue
                    rows = resp.json().get("data") or []
                    if not rows:
                        continue
                    for item in rows[: max(limit * 6, 30)]:
                        price_obj = item.get("price")
                        raw_price = price_obj.get("price") if isinstance(price_obj, dict) else None
                        if raw_price is None:
                            continue
                        try:
                            price = float(raw_price)
                        except (TypeError, ValueError):
                            continue
                        sku = str(item.get("id") or "").strip()
                        if not sku:
                            continue
                        name = sanitize_text(item.get("name"), 120)
                        bc = str(item.get("barcode") or "").strip() or None
                        gs = item.get("gs") if isinstance(item.get("gs"), dict) else {}
                        raw_gs_brand = gs.get("BrandName") or gs.get("Manufacturer_Name")
                        brand_obj = item.get("brand")
                        if raw_gs_brand:
                            brand = sanitize_text(raw_gs_brand, 60) or None
                        elif isinstance(brand_obj, dict):
                            brand = sanitize_text(brand_obj.get("name"), 60) or None
                        else:
                            brand = None
                        is_exact_bc = barcodes_equal(barcode, bc)
                        prop = item.get("prop") if isinstance(item.get("prop"), dict) else {}
                        by_kilo = bool(prop.get("by_kilo"))
                        selling_method = "weight" if by_kilo else "unit"

                        # Extract structured net content / net weight from Rami Levy GS1 metadata.
                        # CRITICAL: Always prefer Net_Content over Net_Weight!
                        # When Net_Content is absent, let an explicit pack size in `name` (e.g. "1 ליטר", "27 יח")
                        # win before falling back to Net_Weight (which often stores mass in grams for 1L liquids or
                        # empty packaging mass like 33.7g for a carton).
                        pdims = gs.get("Product_Dimensions") if isinstance(gs.get("Product_Dimensions"), dict) else {}
                        net_w = pdims.get("Net_Weight") if isinstance(pdims.get("Net_Weight"), dict) else {}
                        net_c = gs.get("Net_Content") if isinstance(gs.get("Net_Content"), dict) else {}
                        if net_c.get("value") and net_c.get("UOM"):
                            w_val = net_c.get("value")
                            w_uom = net_c.get("UOM")
                        elif name and (m_nm := _PACK_SIZE_RE.search(name)) and not m_nm.group(1):
                            # Plain (non-multiplied) pack size in the title beats Net_Weight; multiplied titles
                            # like "16*140גרם" keep the structured path so the wholesaler case-pack guard applies.
                            w_val = None
                            w_uom = None
                        else:
                            w_val = net_w.get("value")
                            w_uom = net_w.get("UOM")
                        up_nis, up_base, pack_base, ppu_label = compute_unit_price(
                            round(price, 2),
                            name=name,
                            weight_value=w_val,
                            weight_uom=w_uom,
                            selling_method=selling_method,
                        )
                        score = score_product_match(
                            cleaned_query or term,
                            name,
                            brand=brand,
                            preferred_brand=preferred_brand,
                            exact_barcode=is_exact_bc,
                            selling_method=selling_method,
                        )
                        cand = ProductMatch(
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
                            available=True,
                            product_url=f"{BASE_URL}/he/online/market?item={sku}",
                            match_score=score,
                            extra={"multiplication": item.get("multiplication", 1)},
                        )
                        prev = by_sku.get(sku)
                        if prev is None or cand.match_score > prev.match_score:
                            by_sku[sku] = cand
                    # If barcode lookup succeeded with an exact match, stop early
                    if barcode and any(m.match_score >= 99.0 for m in by_sku.values()):
                        break
                    # If we already have a strong match (>= 80) and this wasn't a produce singular search needing merge, stop early
                    # Also stop early if a singular produce search already found an exact/near-exact match (>= 90).
                    if by_sku and (
                        (not singular and max(m.match_score for m in by_sku.values()) >= 80.0)
                        or (singular and term == singular and max(m.match_score for m in by_sku.values()) >= 90.0)
                    ):
                        break
                except Exception:
                    continue
        if not by_sku:
            return []
        matches = sort_product_matches(list(by_sku.values()))
        return matches[:limit]

    async def _post_cart(self, items_map: dict[str, str]) -> dict[str, Any]:
        headers = self._auth_headers()
        if not headers:
            raise PermissionError("Rami Levy session credentials not configured.")
        payload = {
            "store": self._store_id(),
            "isClub": 0,
            "supplyAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "items": items_map,
            "meta": None,
        }
        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            resp = await client.post(CART_URL, json=payload, headers=headers)
            resp.raise_for_status()
            return resp.json()

    async def get_cart(self) -> dict[str, Any]:
        sess = self._sessions.load(self.chain_id.value) or {}
        if not self._auth_headers():
            return {
                "chain": self.chain_id.value,
                "supported": True,
                "authenticated": False,
                "items": [],
                "message": "Not authenticated. Configure Rami Levy session via grocery_auth.",
            }
        saved_items = sess.get("last_cart_items") or {}
        return {
            "chain": self.chain_id.value,
            "supported": True,
            "authenticated": True,
            "store": self._store_id(),
            "tracked_items": saved_items,
            "checkout_url": CHECKOUT_URL,
            "note": "Rami Levy /api/v2/cart syncs full cart state; tracked_items reflects the last synced state.",
        }

    async def fill_cart(
        self,
        items: list[CartItemRequest],
        *,
        mode: str = "replace",
    ) -> CartFillResult:
        resolved_by_sku: dict[str, CartLine] = {}
        failed: list[str] = []
        items_map: dict[str, str] = {}
        warnings: list[str] = []

        sess = self._sessions.load(self.chain_id.value) or {}
        pre_existing_count = 0
        if mode == "merge" and isinstance(sess.get("last_cart_items"), dict):
            pre_existing = {str(k): str(v) for k, v in sess["last_cart_items"].items()}
            pre_existing_count = len(pre_existing)
            items_map.update(pre_existing)

        for req in items:
            sku = (req.sku or "").strip()
            name = sanitize_text(req.name or req.query or sku, 100)
            unit_price = float(req.unit_price_nis) if req.unit_price_nis is not None else 0.0
            product_url = f"{BASE_URL}/he/online/market?item={sku}" if sku else CART_PAGE_URL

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

            if sku in resolved_by_sku:
                # Deduplicate identical SKU passed multiple times in the same call
                existing_ln = resolved_by_sku[sku]
                existing_ln.quantity = round(existing_ln.quantity + req.quantity, 3)
                existing_ln.line_total_nis = round(existing_ln.unit_price_nis * existing_ln.quantity, 2)
            else:
                line_total = round(unit_price * req.quantity, 2)
                resolved_by_sku[sku] = CartLine(
                    sku=sku,
                    name=name,
                    quantity=req.quantity,
                    unit_price_nis=unit_price,
                    line_total_nis=line_total,
                    product_url=product_url,
                    status="planned",
                    query=(req.query or "").strip() or None,
                )

            if sku in items_map:
                try:
                    qty_str = f"{float(items_map[sku]) + req.quantity:g}"
                except ValueError:
                    qty_str = f"{req.quantity:g}"
            else:
                qty_str = f"{req.quantity:g}"
            items_map[sku] = qty_str

        resolved_lines = list(resolved_by_sku.values())
        if mode == "merge" and pre_existing_count > 0:
            warnings.append(
                f"Merged {len(resolved_lines)} requested item(s) with {pre_existing_count} pre-existing cart SKU(s) "
                f"(total {len(items_map)} SKUs in live cart). Use mode='replace' for a fresh cart without old items."
            )

        subtotal = round(sum(ln.line_total_nis for ln in resolved_lines), 2)
        headers = self._auth_headers()

        if headers and items_map:
            try:
                api_res = await self._post_cart(items_map)
                api_price = api_res.get("price")
                if isinstance(api_price, (int, float)) and api_price > 0:
                    subtotal = round(float(api_price), 2)
                for ln in resolved_lines:
                    ln.status = "added"
                sess["last_cart_items"] = items_map
                self._sessions.save(self.chain_id.value, sess)
                return CartFillResult(
                    chain=self.chain_id,
                    display_name=self.display_name,
                    mode="api_synced",
                    synced_to_store=True,
                    lines=resolved_lines,
                    failed_items=failed,
                    estimated_subtotal_nis=subtotal,
                    total_cart_skus=len(items_map),
                    checkout_url=CHECKOUT_URL,
                    cart_url=CHECKOUT_URL,
                    browser_handoff_steps=[
                        f"Open {CHECKOUT_URL} to review the live cart, pick delivery slot, and pay."
                    ],
                    warnings=warnings,
                )
            except Exception as exc:
                warnings.append(f"Rami Levy API sync failed ({str(exc)[:120]}); falling back to browser manifest.")
        else:
            warnings.append(
                "Rami Levy session not configured (api_key/ecom_token). "
                "Use the direct item links below or configure session via grocery_auth for 1-shot API fill."
            )

        steps = [
            f"Open {CART_PAGE_URL} in browser and confirm logged in.",
            *[f"Add {ln.quantity:g}x {ln.name} (SKU {ln.sku}) — {ln.product_url}" for ln in resolved_lines],
            f"Open {CHECKOUT_URL} and STOP before payment.",
        ]
        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="browser_handoff",
            synced_to_store=False,
            lines=resolved_lines,
            failed_items=failed,
            estimated_subtotal_nis=subtotal,
            total_cart_skus=len(items_map),
            checkout_url=CHECKOUT_URL,
            cart_url=CART_PAGE_URL,
            browser_handoff_steps=steps,
            warnings=warnings,
        )

    async def clear_cart(self) -> dict[str, Any]:
        if not self._auth_headers():
            return {"chain": self.chain_id.value, "ok": False, "message": "Not authenticated."}
        try:
            await self._post_cart({})
            sess = self._sessions.load(self.chain_id.value) or {}
            sess["last_cart_items"] = {}
            self._sessions.save(self.chain_id.value, sess)
            return {"chain": self.chain_id.value, "ok": True, "message": "Rami Levy cart cleared."}
        except Exception as exc:
            return {"chain": self.chain_id.value, "ok": False, "error": str(exc)[:180]}

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "set_session":
            api_key = str(params.get("api_key") or "").strip()
            ecom_token = str(params.get("ecom_token") or "").strip()
            cookie = str(params.get("cookie") or "").strip()
            store = str(params.get("store") or self._cfg.rami_levy_store_id).strip()
            if not api_key or not ecom_token:
                return {"chain": self.chain_id.value, "ok": False, "message": "api_key and ecom_token are required."}
            self._sessions.save(
                self.chain_id.value,
                {"api_key": api_key, "ecom_token": ecom_token, "cookie": cookie, "store": store},
            )
            return {
                "chain": self.chain_id.value,
                "ok": True,
                "message": f"Rami Levy session saved (store={store}, 0600 permissions).",
            }
        if action == "clear":
            cleared = self._sessions.clear(self.chain_id.value)
            return {"chain": self.chain_id.value, "ok": True, "cleared": cleared}
        return await super().auth_action(action, params)
