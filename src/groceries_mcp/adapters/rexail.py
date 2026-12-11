"""Shared Rexail platform adapter for Israeli produce chains (Freshuk, Adon Leon)."""

from __future__ import annotations

import asyncio
import json
import re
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

REXAIL_API_BASE = "https://client-il.rexail.com"
_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


class RexailProvider(GroceryProvider):
    """Reusable adapter for Rexail-powered Israeli produce storefronts.

    Fetches the storefront's public `jsonWebEncryption` token from `__NEXT_DATA__` once per TTL,
    then loads the entire live catalog in ONE HTTP request from
    `GET https://client-il.rexail.com/client/public/store/catalog` and caches it in memory.
    """

    category = ChainCategory.PRODUCE
    capabilities = ChainCapabilities(
        catalog_api=True,
        barcode_lookup=False,
        cart_api=False,
        cart_read_api=False,
        browser_manifest=True,
        notes=(
            "Public Rexail full-catalog API (cached in memory for fast multi-item produce baskets). "
            "Cart fill returns zero-search direct product URLs for browser handoff."
        ),
    )

    def __init__(
        self,
        config: GroceriesConfig,
        sessions: SessionStore,
        *,
        base_url: str,
        store_label: str = "",
    ) -> None:
        self._cfg = config
        self._sessions = sessions
        self._base_url = base_url.rstrip("/")
        self._store_label = store_label or self._base_url
        self._catalog_lock = asyncio.Lock()
        self._catalog_cache: tuple[float, list[dict[str, Any]]] | None = None

    async def status(self) -> ChainStatus:
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            category=self.category,
            authenticated=False,
            store_context=self._store_label,
            capabilities=self.capabilities,
            auth_hint=f"Public catalog ready ({self._base_url}); cart fill uses direct product links for browser checkout.",
        )

    async def _fetch_catalog(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        if self._catalog_cache and (now - self._catalog_cache[0]) < self._cfg.produce_catalog_ttl_seconds:
            return self._catalog_cache[1]

        async with self._catalog_lock:
            now = time.monotonic()
            if self._catalog_cache and (now - self._catalog_cache[0]) < self._cfg.produce_catalog_ttl_seconds:
                return self._catalog_cache[1]

            headers = {
                "User-Agent": DEFAULT_UA,
                "Accept-Language": "he-IL,he;q=0.9",
            }
            async with httpx.AsyncClient(timeout=max(self._cfg.http_timeout_seconds, 18.0)) as client:
                home = await client.get(f"{self._base_url}/", headers=headers, follow_redirects=True)
                home.raise_for_status()
                m = _NEXT_DATA_RE.search(home.text)
                if not m:
                    raise RuntimeError(f"Missing __NEXT_DATA__ on {self._base_url}")
                nd = json.loads(m.group(1))
                wd = (
                    nd.get("props", {})
                    .get("pageProps", {})
                    .get("initialReduxState", {})
                    .get("store", {})
                    .get("websiteDetails", {})
                )
                jwe = wd.get("jsonWebEncryption")
                if not jwe:
                    raise RuntimeError(f"Missing Rexail jsonWebEncryption on {self._base_url}")

                cat_resp = await client.get(
                    f"{REXAIL_API_BASE}/client/public/store/catalog",
                    headers={
                        "User-Agent": DEFAULT_UA,
                        "X-Website": str(jwe),
                        "X-Source-Platform": "Retailer-Web",
                        "Accept": "application/json",
                    },
                )
                cat_resp.raise_for_status()
                payload = cat_resp.json()
                raw_data = payload.get("data") if isinstance(payload, dict) else payload
                products = raw_data if isinstance(raw_data, list) else []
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
        if item.get("activeForOnline") is False:
            return None
        raw_name = str(item.get("fullName") or item.get("name") or "").replace("\n", " ").strip()
        name = sanitize_text(raw_name, max_len=140)
        if not name:
            return None

        price_raw = item.get("price")
        try:
            price = float(price_raw) if price_raw is not None else 0.0
        except (TypeError, ValueError):
            price = 0.0
        if price <= 0:
            return None

        sold_by_weight = bool(item.get("soldByWeight"))
        selling_method = "weight" if sold_by_weight else "unit"

        # Check selling units if present (Rexail often encodes weight/kg/unit options)
        unit_weight_kg: float | None = None
        selling_units = item.get("productSellingUnits") or []
        if isinstance(selling_units, list):
            for su in selling_units:
                if not isinstance(su, dict):
                    continue
                unit_type = str(su.get("unitType") or su.get("type") or "").lower()
                if unit_type in ("kg", "weight", "kilogram"):
                    selling_method = "weight"
                    break
                if su.get("weightInKg") and unit_weight_kg is None:
                    try:
                        unit_weight_kg = float(su["weightInKg"])
                    except (TypeError, ValueError):
                        pass

        unit_price, unit_base, pack_size, price_per_unit = compute_unit_price(
            price,
            name=name,
            weight_value=unit_weight_kg if (not sold_by_weight and unit_weight_kg) else None,
            weight_uom="kg" if (not sold_by_weight and unit_weight_kg) else None,
            selling_method=selling_method,
        )

        sku = str(item.get("id") or "")
        obf = str(item.get("obfuscatedId") or "").strip()
        product_url = f"{self._base_url}/product-details/{obf}" if obf else f"{self._base_url}/"
        nested_prod = item.get("product") if isinstance(item.get("product"), dict) else {}
        barcode = str(nested_prod.get("barcode") or "").strip() or None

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
            barcode=barcode,
            price_per_unit=price_per_unit,
            unit_price_nis=unit_price,
            unit_price_base=unit_base,
            pack_size_base=pack_size,
            selling_method=selling_method,
            available=True,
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
            if not isinstance(item, dict) or item.get("activeForOnline") is False:
                continue
            raw_name = str(item.get("fullName") or item.get("name") or "").replace("\n", " ").strip()
            if not raw_name:
                continue
            # Fast pre-filter before full fuzzy scoring over 500–2000 items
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

        ranked = sort_product_matches(candidates)
        return ranked[:limit]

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
                # Look up product URL from cached catalog if available
                try:
                    prods = await self._fetch_catalog()
                    for p in prods:
                        if str(p.get("id") or "") == str(sku):
                            obf = str(p.get("obfuscatedId") or "").strip()
                            if obf:
                                product_url = f"{self._base_url}/product-details/{obf}"
                            if not name:
                                name = sanitize_text(str(p.get("fullName") or ""), max_len=140)
                            if price <= 0 and p.get("price"):
                                price = float(p["price"])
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
            checkout_url=f"{self._base_url}/cart",
            cart_url=f"{self._base_url}/cart",
            browser_handoff_steps=[
                f"Open {self._base_url} in browser (logged in with your delivery address).",
                "Open each line's direct product_url and click Add to Cart with the exact quantity.",
                f"Review cart at {self._base_url}/cart and stop before payment.",
            ],
        )


class FreshukProvider(RexailProvider):
    chain_id = ChainId.FRESHUK
    display_name = "פרשוק"

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        super().__init__(
            config,
            sessions,
            base_url=config.freshuk_base_url,
            store_label="פרשוק אונליין (משלוח אונליין)",
        )


class AdonLeonProvider(RexailProvider):
    chain_id = ChainId.ADON_LEON
    display_name = "אדון ליאון"

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        label = (
            "אדון ליאון אונליין"
            if "katz" in config.adon_leon_base_url.lower()
            else "אדון ליאון אונליין"
        )
        super().__init__(
            config,
            sessions,
            base_url=config.adon_leon_base_url,
            store_label=label,
        )
