"""Noy HaSade (נוי השדה) produce chain adapter using its public catalog REST API."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from ..config import GroceriesConfig
from ..models import (
    CartFillResult,
    CartItemRequest,
    CartLine,
    ChainCapabilities,
    ChainCategory,
    ChainId,
    ChainStatus,
    ProductMatch,
)
from ..security import SessionStore, sanitize_text
from .base import (
    DEFAULT_UA,
    GroceryProvider,
    compute_unit_price,
    produce_singular_query,
    score_product_match,
    sort_product_matches,
)


class NoyHasadeProvider(GroceryProvider):
    """Adapter for Noy HaSade (נוי השדה — online delivery).

    Loads the full ~1,800-product catalog in ONE call from `GET https://api.noyhasade.co.il/api/products`
    and caches it in memory (15-minute TTL) for near-instant basket resolution.
    """

    chain_id = ChainId.NOY_HASADE
    display_name = "נוי השדה"
    category = ChainCategory.PRODUCE
    capabilities = ChainCapabilities(
        catalog_api=True,
        barcode_lookup=False,
        cart_api=False,
        cart_read_api=False,
        browser_manifest=True,
        notes=(
            "Public Noy HaSade REST catalog API (cached in memory). "
            "Cart fill returns zero-search direct product URLs for browser handoff."
        ),
    )

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        self._cfg = config
        self._sessions = sessions
        self._base_url = config.noy_hasade_base_url.rstrip("/")
        self._api_url = config.noy_hasade_api_url.rstrip("/")
        self._catalog_lock = asyncio.Lock()
        self._catalog_cache: tuple[float, list[dict[str, Any]]] | None = None

    async def status(self) -> ChainStatus:
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            category=self.category,
            authenticated=False,
            store_context="נוי השדה אונליין",
            capabilities=self.capabilities,
            auth_hint="Public catalog ready (api.noyhasade.co.il); cart fill uses direct product links.",
        )

    async def _fetch_catalog(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        if self._catalog_cache and (now - self._catalog_cache[0]) < self._cfg.produce_catalog_ttl_seconds:
            return self._catalog_cache[1]

        async with self._catalog_lock:
            now = time.monotonic()
            if self._catalog_cache and (now - self._catalog_cache[0]) < self._cfg.produce_catalog_ttl_seconds:
                return self._catalog_cache[1]

            async with httpx.AsyncClient(timeout=max(self._cfg.http_timeout_seconds, 18.0)) as client:
                resp = await client.get(
                    f"{self._api_url}/products",
                    headers={
                        "User-Agent": DEFAULT_UA,
                        "Accept": "application/json",
                        "Accept-Language": "he-IL,he;q=0.9",
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                prods = data.get("products") if isinstance(data, dict) else []
                products = prods if isinstance(prods, list) else []
                self._catalog_cache = (time.monotonic(), products)
                return products

    def _product_to_match(
        self,
        item: dict[str, Any],
        *,
        query: str,
        preferred_brand: str | None = None,
    ) -> ProductMatch | None:
        if not isinstance(item, dict):
            return None
        name = sanitize_text(str(item.get("name") or ""), max_len=140)
        if not name:
            return None

        raw_price = item.get("sale_price") or item.get("price") or item.get("regular_price")
        try:
            price = float(str(raw_price).strip()) if raw_price not in (None, "") else 0.0
        except (TypeError, ValueError):
            price = 0.0
        if price <= 0:
            return None

        available = bool(item.get("stockStatus", True))
        pricing_type = str(item.get("pricingType") or "").lower()
        is_per_100g = bool(item.get("isPer100Gr"))
        is_pack = bool(item.get("isPack"))

        # Noy HaSade: pricingType=="both" or "weight" means price is per 1 kg!
        if is_per_100g:
            selling_method = "unit"
            unit_price, unit_base, pack_size, price_per_unit = (
                round(price, 2),
                "100g",
                100.0,
                f"{price:.2f} ₪ / 100 גרם",
            )
        elif pricing_type in ("both", "weight", "kg") and not is_pack:
            selling_method = "weight"
            unit_price, unit_base, pack_size, price_per_unit = compute_unit_price(
                price,
                name=name,
                selling_method="weight",
            )
        else:
            selling_method = "unit"
            w_val: float | None = None
            try:
                if item.get("weight") not in (None, ""):
                    w_val = float(str(item["weight"]))
            except (TypeError, ValueError):
                w_val = None
            unit_price, unit_base, pack_size, price_per_unit = compute_unit_price(
                price,
                name=name,
                weight_value=w_val if (w_val and w_val > 0) else None,
                weight_uom="kg" if (w_val and w_val > 0) else None,
                selling_method="unit",
            )

        sku = str(item.get("sku") or item.get("id") or "")
        slug = str(item.get("slug") or "").strip()
        product_url = f"{self._base_url}/product/{slug}" if slug else f"{self._base_url}/"

        score = score_product_match(
            query,
            name,
            preferred_brand=preferred_brand,
            selling_method=selling_method,
        )
        return ProductMatch(
            chain=self.chain_id,
            sku=sku,
            name=name,
            price_nis=round(price, 2),
            price_per_unit=price_per_unit,
            unit_price_nis=unit_price,
            unit_price_base=unit_base,
            pack_size_base=pack_size,
            selling_method=selling_method,
            available=available,
            product_url=product_url,
            match_score=score,
        )

    async def search_products(
        self,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        products = await self._fetch_catalog()
        if not products:
            return []

        singular = produce_singular_query(query)
        queries = [query]
        if singular and singular != query:
            queries.append(singular)

        candidates: list[ProductMatch] = []
        for item in products:
            if not isinstance(item, dict):
                continue
            raw_name = str(item.get("name") or "").strip()
            if not raw_name:
                continue
            low_name = raw_name.lower()
            matched_prefilter = False
            for q in queries:
                q_toks = [t for t in q.lower().split() if len(t) >= 2]
                if any(t in low_name or (len(t) >= 4 and t[:-1] in low_name) for t in q_toks):
                    matched_prefilter = True
                    break
            if not matched_prefilter:
                continue

            m = self._product_to_match(item, query=query, preferred_brand=preferred_brand)
            if m and m.match_score >= 35.0:
                candidates.append(m)

        return sort_product_matches(candidates)[:limit]

    async def fill_cart(
        self,
        items: list[CartItemRequest],
        *,
        mode: str = "replace",
    ) -> CartFillResult:
        lines: list[CartLine] = []
        failed: list[str] = []
        subtotal = 0.0

        for req in items:
            sku = req.sku
            name = req.name or req.query or ""
            price = req.unit_price_nis or 0.0
            product_url: str | None = None

            if not sku and req.query:
                hits = await self.search_products(req.query, limit=1)
                if hits:
                    top = hits[0]
                    sku = top.sku
                    name = top.name
                    price = top.price_nis
                    product_url = top.product_url
            elif sku:
                try:
                    for p in await self._fetch_catalog():
                        if str(p.get("sku") or p.get("id") or "") == str(sku):
                            slug = str(p.get("slug") or "").strip()
                            if slug:
                                product_url = f"{self._base_url}/product/{slug}"
                            if not name:
                                name = sanitize_text(str(p.get("name") or ""), max_len=140)
                            if price <= 0:
                                raw_p = p.get("sale_price") or p.get("price") or 0
                                price = float(str(raw_p)) if raw_p else 0.0
                            break
                except Exception:
                    pass

            if not sku:
                failed.append(req.query or req.name or "unknown")
                continue

            line_total = round(price * req.quantity, 2)
            subtotal += line_total
            lines.append(
                CartLine(
                    sku=str(sku),
                    name=name,
                    quantity=req.quantity,
                    unit_price_nis=round(price, 2),
                    line_total_nis=line_total,
                    product_url=product_url or f"{self._base_url}/",
                    status="planned",
                    query=req.query,
                )
            )

        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="browser_handoff",
            synced_to_store=False,
            lines=lines,
            failed_items=failed,
            estimated_subtotal_nis=round(subtotal, 2),
            checkout_url=f"{self._base_url}/checkout",
            cart_url=f"{self._base_url}/cart",
            browser_handoff_steps=[
                f"Open {self._base_url} in browser (logged in with your delivery address).",
                "Open each line's direct product_url and add to cart with the specified quantity.",
                f"Review cart at {self._base_url}/cart and stop before payment.",
            ],
        )
