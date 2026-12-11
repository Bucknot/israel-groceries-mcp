"""Shared WooCommerce Store API & FiboSearch produce adapter (Meshek Meller, Tzahile, Carmella, Shookit)."""

from __future__ import annotations

import asyncio
import html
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

_LD_JSON_RE = re.compile(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)


def _scale_woo_price(raw_val: Any, minor_unit: int | None) -> float:
    """Convert WooCommerce Store API price string/float to NIS."""
    if raw_val in (None, ""):
        return 0.0
    if isinstance(raw_val, (int, float)):
        val = float(raw_val)
        if minor_unit and minor_unit > 0 and isinstance(raw_val, int) and val >= 100:
            return round(val / (10 ** minor_unit), 2)
        return round(val, 2)
    s = str(raw_val).strip().replace(",", "")
    try:
        val = float(s)
    except ValueError:
        return 0.0
    if minor_unit and minor_unit > 0 and "." not in s:
        return round(val / (10 ** minor_unit), 2)
    return round(val, 2)


class WooProduceProvider(GroceryProvider):
    """Reusable adapter for WooCommerce-based Israeli produce chains.

    Supports:
      - Standard WooCommerce Store API (`/wp-json/wc/store/v1/products` or `/wp-json/wc/store/products`)
      - FiboSearch AJAX + product JSON-LD fallback (used by Tzahile where `/wc/store/v1/products` returns 500)
      - Optional authenticated cart sync via WooCommerce Store Cart API (`/wp-json/wc/store/v1/cart/add-item`)
        when a browser session cookie is configured via `grocery_auth(chain=..., action='set_session', params={'cookie': '...'})`.
    """

    category = ChainCategory.PRODUCE

    def __init__(
        self,
        config: GroceriesConfig,
        sessions: SessionStore,
        *,
        base_url: str,
        store_api_prefix: str = "/wp-json/wc/store/v1",
        use_fibosearch: bool = False,
        store_label: str = "",
    ) -> None:
        self._cfg = config
        self._sessions = sessions
        self._base_url = base_url.rstrip("/")
        self._store_api_prefix = store_api_prefix.rstrip("/")
        self._use_fibosearch = use_fibosearch
        self._store_label = store_label or self._base_url
        self._page_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self.capabilities = ChainCapabilities(
            catalog_api=True,
            barcode_lookup=False,
            cart_api=True,
            cart_read_api=True,
            browser_manifest=True,
            notes=(
                "WooCommerce Store API produce catalog + optional authenticated Store Cart API sync "
                "(requires browser session cookie via grocery_auth); falls back to direct product URLs."
            ),
        )

    def _cookie(self) -> str | None:
        sess = self._sessions.load(self.chain_id.value) or {}
        c = str(sess.get("cookie") or "").strip()
        return c or None

    async def status(self) -> ChainStatus:
        authed = bool(self._cookie())
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            category=self.category,
            authenticated=authed,
            store_context=self._store_label,
            capabilities=self.capabilities,
            auth_hint=(
                "Authenticated session cookie loaded for WooCommerce Store Cart API."
                if authed
                else f"Public catalog ready ({self._base_url}); set browser cookie via grocery_auth for 1-shot cart sync, or use direct product links."
            ),
        )

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "clear":
            self._sessions.clear(self.chain_id.value)
            return {"chain": self.chain_id.value, "ok": True, "authenticated": False}
        if action == "set_session":
            cookie = str(params.get("cookie") or "").strip()
            if not cookie:
                return {"chain": self.chain_id.value, "ok": False, "error": "Provide 'cookie' from browser session."}
            self._sessions.save(self.chain_id.value, {"cookie": cookie})
            return {"chain": self.chain_id.value, "ok": True, "authenticated": True}
        return await super().auth_action(action, params)

    def _woo_item_to_match(
        self,
        item: dict[str, Any],
        *,
        query: str,
        preferred_brand: str | None = None,
    ) -> ProductMatch | None:
        if not isinstance(item, dict):
            return None
        name = sanitize_text(html.unescape(str(item.get("name") or "")), max_len=140)
        if not name:
            return None

        prices = item.get("prices") if isinstance(item.get("prices"), dict) else {}
        minor_unit = prices.get("currency_minor_unit")
        if minor_unit is None:
            minor_unit = prices.get("decimals")
        # Carmella uses float prices (e.g. 29.9 with decimals=2), while Woo v1 uses integer string ("2990" with currency_minor_unit=2)
        minor_int = int(minor_unit) if isinstance(minor_unit, int) else None

        price = _scale_woo_price(prices.get("price"), minor_int)
        selling_method = "unit"

        # Crucial produce accuracy fix:
        # On variable produce items (e.g. Meshek Meller cucumber: min_amount=1.53 per piece, max_amount=13.90 per kg),
        # `price_range` exposes both per-unit and per-kg options. Prefer max_amount as the per-kg price when
        # the ratio suggests unit-vs-kg (e.g. min < 5 NIS and max >= 2.5 * min).
        price_range = prices.get("price_range")
        if isinstance(price_range, dict):
            min_p = _scale_woo_price(price_range.get("min_amount"), minor_int)
            max_p = _scale_woo_price(price_range.get("max_amount"), minor_int)
            if min_p > 0 and max_p > min_p * 2.2 and min_p <= 6.5:
                price = max_p
                selling_method = "weight"

        if price <= 0:
            return None

        # Detect weight pricing from Hebrew product title / description cues
        low_name = name.lower()
        if any(tok in low_name for tok in ('ק"ג', "ק״ג", "קילו", "לקילו", "ל-ק", "1 קג")):
            selling_method = "weight"

        unit_price, unit_base, pack_size, price_per_unit = compute_unit_price(
            price,
            name=name,
            selling_method=selling_method,
        )

        sku = str(item.get("id") or item.get("sku") or "")
        product_url = str(item.get("permalink") or f"{self._base_url}/")
        available = bool(item.get("is_in_stock", True))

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

    async def _search_woo_store_api(
        self,
        query: str,
        *,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        singular = produce_singular_query(query)
        search_terms = [singular or query]
        if singular and singular != query:
            search_terms.append(query)

        headers = {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Accept-Language": "he-IL,he;q=0.9",
        }
        seen_skus: set[str] = set()
        matches: list[ProductMatch] = []

        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            for term in search_terms:
                resp = await client.get(
                    f"{self._base_url}{self._store_api_prefix}/products",
                    params={"search": term, "per_page": min(max(limit * 3, 10), 20)},
                    headers=headers,
                    follow_redirects=True,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                if not isinstance(data, list):
                    continue
                for item in data:
                    m = self._woo_item_to_match(item, query=query, preferred_brand=preferred_brand)
                    if m and m.sku not in seen_skus:
                        seen_skus.add(m.sku)
                        matches.append(m)
                if any(m.match_score >= 70.0 and m.available for m in matches):
                    break

        return sort_product_matches(matches)[:limit]

    async def _fetch_jsonld_product(self, client: httpx.AsyncClient, url: str) -> dict[str, Any] | None:
        now = time.monotonic()
        cached = self._page_cache.get(url)
        if cached and (now - cached[0]) < self._cfg.produce_catalog_ttl_seconds:
            return cached[1]
        try:
            resp = await client.get(
                url,
                headers={"User-Agent": DEFAULT_UA, "Accept-Language": "he-IL,he;q=0.9"},
                follow_redirects=True,
            )
            if resp.status_code != 200:
                return None
            for raw_ld in _LD_JSON_RE.findall(resp.text):
                try:
                    parsed = json.loads(raw_ld)
                except json.JSONDecodeError:
                    continue
                objs = parsed if isinstance(parsed, list) else [parsed]
                for obj in objs:
                    if not isinstance(obj, dict):
                        continue
                    if obj.get("@type") == "Product":
                        self._page_cache[url] = (now, obj)
                        return obj
                    graph = obj.get("@graph")
                    if isinstance(graph, list):
                        for g in graph:
                            if isinstance(g, dict) and g.get("@type") == "Product":
                                self._page_cache[url] = (now, g)
                                return g
        except Exception:
            return None
        return None

    async def _search_fibosearch(
        self,
        query: str,
        *,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        singular = produce_singular_query(query)
        search_terms = [singular or query]
        if singular and singular != query:
            search_terms.append(query)

        headers = {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Accept-Language": "he-IL,he;q=0.9",
        }
        suggestions: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            for term in search_terms:
                resp = await client.get(
                    f"{self._base_url}/",
                    params={"wc-ajax": "dgwt_wcas_ajax_search", "s": term},
                    headers=headers,
                    follow_redirects=True,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                for s in (data.get("suggestions") or []):
                    if not isinstance(s, dict):
                        continue
                    pid = str(s.get("post_id") or "")
                    url = str(s.get("url") or "")
                    if not pid or not url or pid in seen_ids:
                        continue
                    seen_ids.add(pid)
                    suggestions.append(s)
                if len(suggestions) >= limit:
                    break

            top_sugg = suggestions[: max(limit, 5)]
            ld_results = await asyncio.gather(
                *(self._fetch_jsonld_product(client, str(s["url"])) for s in top_sugg),
                return_exceptions=True,
            )

        matches: list[ProductMatch] = []
        for s, ld in zip(top_sugg, ld_results):
            if isinstance(ld, Exception) or not isinstance(ld, dict):
                continue
            name = sanitize_text(html.unescape(str(ld.get("name") or s.get("value") or "")), max_len=140)
            offers = ld.get("offers")
            offer = offers[0] if isinstance(offers, list) and offers else (offers if isinstance(offers, dict) else {})
            raw_price = offer.get("price") or offer.get("highPrice") or offer.get("lowPrice")
            try:
                price = float(str(raw_price)) if raw_price not in (None, "") else 0.0
            except (TypeError, ValueError):
                price = 0.0
            if price <= 0 or not name:
                continue

            avail_str = str(offer.get("availability") or "").lower()
            available = "outofstock" not in avail_str
            selling_method = "weight" if any(k in name.lower() for k in ('ק"ג', "ק״ג", "קילו")) else "unit"
            unit_price, unit_base, pack_size, price_per_unit = compute_unit_price(
                price,
                name=name,
                selling_method=selling_method,
            )
            score = score_product_match(
                query,
                name,
                preferred_brand=preferred_brand,
                selling_method=selling_method,
            )
            matches.append(
                ProductMatch(
                    chain=self.chain_id,
                    sku=str(s.get("post_id") or ld.get("sku") or ""),
                    name=name,
                    price_nis=round(price, 2),
                    price_per_unit=price_per_unit,
                    unit_price_nis=unit_price,
                    unit_price_base=unit_base,
                    pack_size_base=pack_size,
                    selling_method=selling_method,
                    available=available,
                    product_url=str(s.get("url") or f"{self._base_url}/"),
                    match_score=score,
                )
            )

        return sort_product_matches(matches)[:limit]

    async def search_products(
        self,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        if self._use_fibosearch:
            return await self._search_fibosearch(query, preferred_brand=preferred_brand, limit=limit)
        return await self._search_woo_store_api(query, preferred_brand=preferred_brand, limit=limit)

    async def get_cart(self) -> dict[str, Any]:
        cookie = self._cookie()
        if not cookie:
            return {
                "chain": self.chain_id.value,
                "supported": True,
                "authenticated": False,
                "items": [],
                "message": f"Set browser cookie via grocery_auth(chain='{self.chain_id.value}', action='set_session', params={{'cookie': '...'}}) to read live cart.",
            }
        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            resp = await client.get(
                f"{self._base_url}{self._store_api_prefix}/cart",
                headers={"User-Agent": DEFAULT_UA, "Cookie": cookie, "Accept": "application/json"},
            )
            if resp.status_code != 200:
                return {"chain": self.chain_id.value, "supported": True, "authenticated": False, "items": [], "error": f"HTTP {resp.status_code}"}
            data = resp.json()
            return {
                "chain": self.chain_id.value,
                "supported": True,
                "authenticated": True,
                "items": data.get("items") or [],
                "items_count": data.get("items_count"),
            }

    async def clear_cart(self) -> dict[str, Any]:
        cookie = self._cookie()
        if not cookie:
            return {"chain": self.chain_id.value, "ok": False, "message": "Not authenticated."}
        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            cart_resp = await client.get(
                f"{self._base_url}{self._store_api_prefix}/cart",
                headers={"User-Agent": DEFAULT_UA, "Cookie": cookie, "Accept": "application/json"},
            )
            if cart_resp.status_code != 200:
                return {"chain": self.chain_id.value, "ok": False, "error": f"HTTP {cart_resp.status_code}"}
            nonce = cart_resp.headers.get("nonce") or cart_resp.headers.get("x-wc-store-api-nonce") or ""
            items = (cart_resp.json() or {}).get("items") or []
            for it in items:
                key = it.get("key")
                if key:
                    await client.post(
                        f"{self._base_url}{self._store_api_prefix}/cart/remove-item",
                        headers={"User-Agent": DEFAULT_UA, "Cookie": cookie, "Nonce": nonce, "Content-Type": "application/json"},
                        json={"key": key},
                    )
            return {"chain": self.chain_id.value, "ok": True, "removed": len(items)}

    async def fill_cart(
        self,
        items: list[CartItemRequest],
        *,
        mode: str = "replace",
    ) -> CartFillResult:
        resolved_lines: list[tuple[CartItemRequest, str, str, float, str | None]] = []
        failed: list[str] = []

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
            if not sku:
                failed.append(req.query or req.name or "unknown")
                continue
            resolved_lines.append((req, str(sku), name, price, product_url))

        cookie = self._cookie()
        synced = False
        cart_lines: list[CartLine] = []
        subtotal = 0.0
        warnings: list[str] = []

        if cookie and resolved_lines:
            try:
                async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
                    if mode == "replace":
                        await self.clear_cart()
                    cart_resp = await client.get(
                        f"{self._base_url}{self._store_api_prefix}/cart",
                        headers={"User-Agent": DEFAULT_UA, "Cookie": cookie, "Accept": "application/json"},
                    )
                    nonce = cart_resp.headers.get("nonce") or cart_resp.headers.get("x-wc-store-api-nonce") or ""
                    if cart_resp.status_code == 200 and nonce:
                        added_any = False
                        for req, sku, name, price, purl in resolved_lines:
                            qty_int = max(1, int(round(req.quantity)))
                            add_resp = await client.post(
                                f"{self._base_url}{self._store_api_prefix}/cart/add-item",
                                headers={
                                    "User-Agent": DEFAULT_UA,
                                    "Cookie": cookie,
                                    "Nonce": nonce,
                                    "Content-Type": "application/json",
                                },
                                json={"id": int(sku) if sku.isdigit() else sku, "quantity": qty_int},
                            )
                            ok_add = add_resp.status_code in (200, 201)
                            if ok_add:
                                added_any = True
                            line_total = round(price * req.quantity, 2)
                            subtotal += line_total
                            cart_lines.append(
                                CartLine(
                                    sku=sku,
                                    name=name,
                                    quantity=req.quantity,
                                    unit_price_nis=round(price, 2),
                                    line_total_nis=line_total,
                                    product_url=purl or f"{self._base_url}/?p={sku}",
                                    status="added" if ok_add else "failed",
                                    note=None if ok_add else f"HTTP {add_resp.status_code}",
                                    query=req.query,
                                )
                            )
                            if not ok_add:
                                failed.append(name or sku)
                        synced = added_any and not failed
            except Exception as exc:
                warnings.append(f"Woo Store Cart API sync failed ({str(exc)[:100]}); falling back to browser handoff.")
                cart_lines = []
                subtotal = 0.0

        if not cart_lines:
            for req, sku, name, price, purl in resolved_lines:
                line_total = round(price * req.quantity, 2)
                subtotal += line_total
                cart_lines.append(
                    CartLine(
                        sku=sku,
                        name=name,
                        quantity=req.quantity,
                        unit_price_nis=round(price, 2),
                        line_total_nis=line_total,
                        product_url=purl or f"{self._base_url}/?p={sku}",
                        status="planned",
                        query=req.query,
                    )
                )

        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="api_synced" if synced else "browser_handoff",
            synced_to_store=synced,
            lines=cart_lines,
            failed_items=failed,
            estimated_subtotal_nis=round(subtotal, 2),
            total_cart_skus=len([ln for ln in cart_lines if ln.status == "added"]) if synced else None,
            checkout_url=f"{self._base_url}/checkout/",
            cart_url=f"{self._base_url}/cart/",
            browser_handoff_steps=(
                []
                if synced
                else [
                    f"Open {self._base_url} in browser.",
                    "Open each line's direct product_url and click Add to Cart.",
                    f"Review cart at {self._base_url}/cart/ and stop before payment.",
                ]
            ),
            warnings=warnings,
        )


class MeshekMellerProvider(WooProduceProvider):
    chain_id = ChainId.MESHEK_MELLER
    display_name = "משק מלר"

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        super().__init__(
            config,
            sessions,
            base_url=config.meshek_meller_base_url,
            store_api_prefix="/wp-json/wc/store/v1",
            store_label="משק מלר אונליין",
        )


class TzahileProvider(WooProduceProvider):
    chain_id = ChainId.TZAHILE
    display_name = "צחיל'ה"

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        super().__init__(
            config,
            sessions,
            base_url=config.tzahile_base_url,
            store_api_prefix="/wp-json/wc/store/v1",
            use_fibosearch=True,
            store_label="צחיל'ה אונליין",
        )


class CarmellaProvider(WooProduceProvider):
    chain_id = ChainId.CARMELLA
    display_name = "כרמלה"

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        super().__init__(
            config,
            sessions,
            base_url=config.carmella_base_url,
            store_api_prefix="/wp-json/wc/store",
            store_label="כרמלה אונליין (משלוח יומי)",
        )


class ShookitProvider(WooProduceProvider):
    chain_id = ChainId.SHOOKIT
    display_name = "שוקיט"

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        super().__init__(
            config,
            sessions,
            base_url=config.shookit_base_url,
            store_api_prefix="/wp-json/wc/store/v1",
            store_label="שוקיט אונליין (משלוח אונליין)",
        )
