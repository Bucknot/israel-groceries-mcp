"""Wolt Market adapter: fast public retail item search + shared Wolt __wrtoken auth."""

from __future__ import annotations

import json
import time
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
from .base import DEFAULT_UA, GroceryProvider, compute_unit_price, score_product_match, sort_product_matches

CONSUMER_API = "https://consumer-api.wolt.com"
RESTAURANT_API = "https://restaurant-api.wolt.com"
AUTH_REFRESH_URL = "https://authentication.wolt.com/v1/wauth/refresh"


class WoltMarketProvider(GroceryProvider):
    chain_id = ChainId.WOLT_MARKET
    display_name = "וולט מרקט"
    capabilities = ChainCapabilities(
        catalog_api=True,
        barcode_lookup=False,
        cart_api=False,
        cart_read_api=False,
        browser_manifest=True,
        notes=(
            "Fast public Wolt retail assortment search works without login (default: wolt-market-bialik). "
            "Can reuse Wolt __wrtoken session from groceries-mcp or food-mcp."
        ),
    )

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        self._cfg = config
        self._sessions = sessions

    def _venue_slug(self) -> str:
        sess = self._sessions.load(self.chain_id.value) or {}
        return str(sess.get("venue_slug") or self._cfg.wolt_market_slug)

    def _headers(self, access_token: str | None = None) -> dict[str, str]:
        h = {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Accept-Language": self._cfg.default_lang,
            "App-Language": self._cfg.default_lang,
            "Platform": "Web",
            "Content-Type": "application/json",
        }
        if access_token:
            h["Authorization"] = f"Bearer {access_token}"
        return h

    def _load_wolt_session(self) -> dict[str, Any] | None:
        sess = self._sessions.load(self.chain_id.value)
        if sess and (sess.get("refresh_token") or sess.get("access_token")):
            return sess
        # Automatically reuse food-mcp's saved Wolt session if present!
        food_wolt = self._cfg.food_mcp_sessions_dir / "wolt.json"
        if food_wolt.exists():
            try:
                data = json.loads(food_wolt.read_text(encoding="utf-8"))
                if isinstance(data, dict) and (data.get("refresh_token") or data.get("access_token")):
                    return data
            except (OSError, json.JSONDecodeError):
                pass
        return None

    async def _get_access_token(self) -> str | None:
        sess = self._load_wolt_session()
        if not sess:
            return None
        now = int(time.time())
        if sess.get("access_token") and int(sess.get("expires_at", 0)) > now + 60:
            return str(sess["access_token"])
        refresh_token = sess.get("refresh_token")
        if not refresh_token:
            return None
        try:
            async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
                resp = await client.post(
                    AUTH_REFRESH_URL,
                    json={"refresh_token": refresh_token},
                    headers={"Content-Type": "application/json"},
                )
                if resp.status_code != 200:
                    return None
                data = resp.json()
                access = data.get("access_token")
                if not access:
                    return None
                new_sess = dict(sess)
                new_sess.update(
                    {
                        "access_token": access,
                        "refresh_token": data.get("refresh_token") or refresh_token,
                        "expires_at": now + int(data.get("expires_in", 1500)),
                    }
                )
                self._sessions.save(self.chain_id.value, new_sess)
                return str(access)
        except Exception:
            return None

    async def status(self) -> ChainStatus:
        slug = self._venue_slug()
        token = await self._get_access_token()
        if not token:
            return ChainStatus(
                chain=self.chain_id,
                display_name=self.display_name,
                authenticated=False,
                store_context=f"venue={slug}",
                capabilities=self.capabilities,
                auth_hint=(
                    f"Live Wolt Market catalog search is ready ({slug}). "
                    "Sign into Wolt in browser or set __wrtoken via grocery_auth(chain='wolt_market', ...)."
                ),
            )
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=True,
            store_context=f"venue={slug}",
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
        q = (query or barcode or "").strip()
        if not q:
            return []
        slug = self._venue_slug()
        url = f"{CONSUMER_API}/consumer-api/consumer-assortment/v1/venues/slug/{slug}/assortment/items/search?language={self._cfg.default_lang}"
        try:
            async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
                resp = await client.post(url, json={"q": q}, headers=self._headers())
                if resp.status_code != 200:
                    return []
                items = resp.json().get("items") or []
        except Exception:
            return []

        matches: list[ProductMatch] = []
        for raw in items[: max(limit * 3, 15)]:
            if not isinstance(raw, dict):
                continue
            sku = str(raw.get("id") or "").strip()
            if not sku:
                continue
            price_agorot = raw.get("price")
            if not isinstance(price_agorot, (int, float)):
                continue
            price_nis = round(float(price_agorot) / 100.0, 2)
            name = sanitize_text(raw.get("name"), 120)
            available = raw.get("disabled_info") is None and bool(raw.get("is_available", True))
            unit_info = sanitize_text(raw.get("unit_info"), 40) or None
            up_nis, up_base, pack_base, ppu_label = compute_unit_price(
                price_nis,
                name=name,
                weight_text=unit_info,
                selling_method="unit",
            )
            score = score_product_match(q, name, preferred_brand=preferred_brand)
            matches.append(
                ProductMatch(
                    chain=self.chain_id,
                    sku=sku,
                    name=name,
                    price_nis=price_nis,
                    price_per_unit=ppu_label,
                    unit_price_nis=up_nis,
                    unit_price_base=up_base,
                    pack_size_base=pack_base,
                    available=available,
                    product_url=f"https://wolt.com/he/isr/tel-aviv/venue/{slug}/itemid-{sku}",
                    match_score=score,
                )
            )
        return sort_product_matches(matches)[:limit]

    async def fill_cart(
        self,
        items: list[CartItemRequest],
        *,
        mode: str = "merge",
    ) -> CartFillResult:
        slug = self._venue_slug()
        venue_url = f"https://wolt.com/he/isr/tel-aviv/venue/{slug}"
        lines: list[CartLine] = []
        failed: list[str] = []

        for req in items:
            sku = (req.sku or "").strip()
            name = sanitize_text(req.name or req.query or sku, 100)
            unit_price = 0.0
            product_url = f"{venue_url}/itemid-{sku}" if sku else venue_url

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
        steps = [
            f"Open {venue_url} in browser (ensure your delivery address is selected).",
            *[f"Open {ln.product_url} and add {ln.quantity:g}x {ln.name} (₪{ln.line_total_nis:.2f})" for ln in lines],
            "Open the Wolt checkout drawer to read exact delivery + service fee and STOP before clicking 'לביצוע ההזמנה'.",
        ]
        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="browser_handoff",
            synced_to_store=False,
            lines=lines,
            failed_items=failed,
            estimated_subtotal_nis=subtotal,
            checkout_url=venue_url,
            cart_url=venue_url,
            browser_handoff_steps=steps,
            warnings=[
                "Wolt Market basket is prepared with direct itemid URLs (zero search clicks needed in browser)."
            ],
        )

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "set_refresh_token":
            rt = str(params.get("refresh_token") or "").strip()
            slug = str(params.get("venue_slug") or self._cfg.wolt_market_slug).strip()
            if not rt:
                return {"chain": self.chain_id.value, "ok": False, "message": "refresh_token is required."}
            self._sessions.save(self.chain_id.value, {"refresh_token": rt, "venue_slug": slug})
            return {"chain": self.chain_id.value, "ok": True, "message": f"Wolt Market session saved (venue={slug})."}
        if action == "set_venue":
            slug = str(params.get("venue_slug") or "").strip()
            if not slug:
                return {"chain": self.chain_id.value, "ok": False, "message": "venue_slug is required."}
            sess = self._sessions.load(self.chain_id.value) or {}
            sess["venue_slug"] = slug
            self._sessions.save(self.chain_id.value, sess)
            return {"chain": self.chain_id.value, "ok": True, "message": f"Wolt Market venue set to {slug}."}
        if action == "clear":
            cleared = self._sessions.clear(self.chain_id.value)
            return {"chain": self.chain_id.value, "ok": True, "cleared": cleared}
        return await super().auth_action(action, params)
