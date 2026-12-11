"""Victory Online adapter (Next.js storefront + public Algolia product catalog)."""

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

BASE_URL = "https://www.victoryonline.co.il"
ALGOLIA_APP_ID = "QF3L7C47QU"
ALGOLIA_SEARCH_KEY = "0abb07df3782882c383198f99009782d"
ALGOLIA_INDEX = "products"
ALGOLIA_QUERY_URL = f"https://{ALGOLIA_APP_ID}-dsn.algolia.net/1/indexes/{ALGOLIA_INDEX}/query"


class VictoryProvider(GroceryProvider):
    chain_id = ChainId.VICTORY
    display_name = "ויקטורי אונליין"
    capabilities = ChainCapabilities(
        catalog_api=True,
        barcode_lookup=True,
        cart_api=False,
        cart_read_api=False,
        browser_manifest=True,
        notes=(
            "Public Victory Online catalog search (Algolia index) works without login, including GS1 barcode lookup "
            "and direct product URLs. Cart filling returns a zero-search browser handoff manifest."
        ),
    )

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        self._cfg = config
        self._sessions = sessions

    def _branch_id(self) -> str | None:
        sess = self._sessions.load(self.chain_id.value) or {}
        bid = str(sess.get("branch_id") or self._cfg.victory_branch_id or "").strip()
        return bid or None

    def _algolia_headers(self) -> dict[str, str]:
        return {
            "User-Agent": DEFAULT_UA,
            "X-Algolia-Application-Id": ALGOLIA_APP_ID,
            "X-Algolia-API-Key": ALGOLIA_SEARCH_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def status(self) -> ChainStatus:
        branch_id = self._branch_id()
        sess = self._sessions.load(self.chain_id.value) or {}
        has_auth = bool(sess.get("cookie") or sess.get("auth_token"))
        ctx = f"branch={branch_id}" if branch_id else "national online catalog"
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=has_auth,
            store_context=ctx,
            capabilities=self.capabilities,
            auth_hint=(
                None
                if has_auth
                else (
                    "Live Victory Online catalog search and barcode lookup are ready without login. "
                    "Cart fill returns direct product URLs for zero-search browser handoff. "
                    "Optional: set a branch_id via grocery_auth(chain='victory', action='set_session', "
                    "params={'branch_id': '55'})."
                )
            ),
        )

    def _parse_hits(
        self,
        hits: list[dict[str, Any]],
        *,
        query: str,
        barcode: str | None,
        preferred_brand: str | None,
        branch_id: str | None,
    ) -> list[ProductMatch]:
        matches: list[ProductMatch] = []
        bc_clean = barcode.strip() if barcode else None

        for hit in hits:
            raw_price = hit.get("price")
            if raw_price is None:
                continue
            try:
                price = float(raw_price)
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue

            sku = str(hit.get("id") or hit.get("objectID") or "").strip()
            if not sku:
                continue

            name = sanitize_text(hit.get("name"), 120)
            if not name:
                continue

            weight_text = sanitize_text(hit.get("weightText"), 40)
            if weight_text and weight_text not in name:
                display_name = f"{name} {weight_text}".strip()
            else:
                display_name = name

            raw_bc = str(hit.get("sku") or "").strip()
            bc = raw_bc if raw_bc else None
            brand = sanitize_text(hit.get("brand"), 60) or None
            price_per_unit = sanitize_text(hit.get("pricePerUnit"), 40) or None
            is_weight = bool(hit.get("isWeight"))
            selling_method = "weight" if is_weight else "unit"
            up_nis, up_base, pack_base, ppu_label = compute_unit_price(
                round(price, 2),
                name=display_name,
                weight_text=weight_text,
                selling_method=selling_method,
            )

            in_stock = bool(hit.get("inStock", True))
            in_stock_branches = hit.get("inStockBranches")
            if branch_id and isinstance(in_stock_branches, list) and in_stock_branches:
                in_stock = in_stock and (branch_id in [str(b) for b in in_stock_branches])

            slug = str(hit.get("slug") or "").strip()
            if slug:
                product_url = f"{BASE_URL}/product/{quote(slug, safe='-')}"
            else:
                product_url = f"{BASE_URL}/search?q={quote(raw_bc or name)}"

            is_exact_bc = barcodes_equal(bc_clean, bc)
            score = score_product_match(
                query,
                display_name,
                brand=brand,
                preferred_brand=preferred_brand,
                exact_barcode=is_exact_bc,
                selling_method=selling_method,
            )

            matches.append(
                ProductMatch(
                    chain=self.chain_id,
                    sku=sku,
                    name=display_name,
                    price_nis=round(price, 2),
                    barcode=bc,
                    brand=brand,
                    price_per_unit=ppu_label or price_per_unit,
                    unit_price_nis=up_nis,
                    unit_price_base=up_base,
                    pack_size_base=pack_base,
                    selling_method=selling_method,
                    available=in_stock,
                    product_url=product_url,
                    match_score=score,
                    extra={"slug": slug} if slug else {},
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
        search_terms: list[str] = []
        for candidate in [barcode, norm_q, singular_q]:
            if candidate and candidate.strip() and candidate.strip() not in search_terms:
                search_terms.append(candidate.strip())
        if not search_terms:
            return []

        branch_id = self._branch_id()
        hits_per_page = max(limit * 4, 15)
        best_by_sku: dict[str, ProductMatch] = {}

        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            for term in search_terms:
                try:
                    resp = await client.post(
                        ALGOLIA_QUERY_URL,
                        json={"query": term, "hitsPerPage": hits_per_page},
                        headers=self._algolia_headers(),
                    )
                    if resp.status_code != 200:
                        continue
                    hits = resp.json().get("hits") or []
                    if not hits:
                        continue
                    parsed = self._parse_hits(
                        hits,
                        query=query or term,
                        barcode=barcode,
                        preferred_brand=preferred_brand,
                        branch_id=branch_id,
                    )
                    for m in parsed:
                        prev = best_by_sku.get(m.sku)
                        if prev is None or m.match_score > prev.match_score:
                            best_by_sku[m.sku] = m
                    # If we found an exact barcode hit, return immediately
                    if barcode and any(m.match_score >= 99.0 for m in parsed):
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
            name = sanitize_text(req.name or req.query or sku, 120)
            unit_price = 0.0
            product_url = f"{BASE_URL}/search?q={quote(sku or name)}"

            if req.query and not sku:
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
            elif sku:
                # Try to enrich price/direct slug URL if only SKU was passed
                lookup_q = req.query or sku
                found = await self.search_products(lookup_q, limit=5)
                matched = next((m for m in found if m.sku == sku or m.barcode == sku), None)
                if matched:
                    name = matched.name
                    unit_price = matched.price_nis
                    product_url = matched.product_url or product_url
            else:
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
        cart_url = f"{BASE_URL}/cart"
        checkout_url = f"{BASE_URL}/checkout"
        steps = [
            f"Ensure logged into {BASE_URL} in browser.",
            *[f"Open {ln.product_url} and add qty {ln.quantity:g} ({ln.name})" for ln in lines],
            f"Open {cart_url} to review the cart and STOP before payment.",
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
            warnings=[
                "Victory Online cart fill uses direct product URLs (zero-search browser handoff)."
            ],
        )

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "set_session":
            branch_id = str(params.get("branch_id") or "").strip()
            cookie = str(params.get("cookie") or "").strip()
            auth_token = str(params.get("auth_token") or "").strip()
            if not branch_id and not cookie and not auth_token:
                return {
                    "chain": self.chain_id.value,
                    "ok": False,
                    "message": "Provide at least one of branch_id, cookie, or auth_token.",
                }
            self._sessions.save(
                self.chain_id.value,
                {"branch_id": branch_id, "cookie": cookie, "auth_token": auth_token},
            )
            return {
                "chain": self.chain_id.value,
                "ok": True,
                "message": f"Victory Online settings saved (branch={branch_id or 'all'}, 0600 permissions).",
            }
        if action == "clear":
            cleared = self._sessions.clear(self.chain_id.value)
            return {"chain": self.chain_id.value, "ok": True, "cleared": cleared}
        return await super().auth_action(action, params)
