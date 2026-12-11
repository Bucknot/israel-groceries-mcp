"""Shufersal Online adapter: public SAP Hybris search + authenticated cart API + direct product URLs."""

from __future__ import annotations

import asyncio
import html as html_lib
import re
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
    infer_barcode_from_shufersal_sku,
    is_store_private_label_barcode,
    score_product_match,
    sort_product_matches,
)

BASE_URL = "https://www.shufersal.co.il"
SEARCH_URL = f"{BASE_URL}/online/he/search/results"
CART_ADD_URL = f"{BASE_URL}/online/he/cart/add"
CART_LOAD_URL = f"{BASE_URL}/online/he/cart/load"
CART_PAGE_URL = f"{BASE_URL}/online/he/cart"
CHECKOUT_URL = f"{BASE_URL}/online/he/checkout"

_ARTICLE_RE = re.compile(r"<article\b([^>]*)>(.*?)</article>", re.DOTALL | re.IGNORECASE)
_ATTR_RE = re.compile(r'([a-zA-Z0-9_-]+)\s*=\s*"([^"]*)"')
_NAME_LINK_RE = re.compile(
    r'<h3[^>]*class="[^"]*miglog-prod-name[^"]*"[^>]*>.*?<a\b([^>]*)>(.*?)</a>',
    re.DOTALL | re.IGNORECASE,
)
_TOTAL_PRIZE_RE = re.compile(
    r'class="[^"]*miglog-prod-totalPrize[^"]*"[^>]*>(.*?)</(?:span|div|p|td)',
    re.DOTALL | re.IGNORECASE,
)
_TOTAL_DISC_RE = re.compile(
    r'class="[^"]*miglog-prod-totalDiscount[^"]*"[^>]*>(.*?)</(?:span|div|p|td)',
    re.DOTALL | re.IGNORECASE,
)
_SUMMARY_TOTAL_RE = re.compile(
    r'class="[^"]*miglog-cart-summary-totalprice[^"]*"[^>]*>(.*?)</span>\s*(?:<button|</div|</span)',
    re.DOTALL | re.IGNORECASE,
)
_SUMMARY_TOTAL_FALLBACK_RE = re.compile(
    r'class="[^"]*miglog-cart-summary-totalprice[^"]*"[^>]*>([^<]*)',
    re.DOTALL | re.IGNORECASE,
)
_DISCOUNT_BOTTOM_RE = re.compile(
    r'class="(?:[^"]*\s)?(?:discountCartBottom|totalDiscount)(?:\s[^"]*)?"[^>]*>(.*?)</(?:span|div|p)',
    re.DOTALL | re.IGNORECASE,
)
_SUMMARY_ITEMNUM_RE = re.compile(
    r'class="[^"]*miglog-cart-summary-itemnum[^"]*"[^>]*>\s*(\d+)\s*<',
    re.IGNORECASE,
)
_NUM_RE = re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?")
_TAG_RE = re.compile(r"<[^>]+>")


def _extract_first_float(raw: str | None) -> float | None:
    if not raw:
        return None
    cleaned = html_lib.unescape(_TAG_RE.sub(" ", raw))
    m = _NUM_RE.search(cleaned)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def parse_shufersal_cart_html(raw_html: str) -> dict[str, Any]:
    """Deterministically parse Shufersal `/online/he/cart/load?restoreCart=true` HTML.

    Extracts every `article.miglog-prod` item (SKU, inferred barcode, private-label flag,
    quantity, gross line total, promo discount, net line total) AND official promo-inclusive
    cart totals (`.miglog-cart-summary-totalprice`, `.discountCartBottom`).
    Never treats hidden `.miglog-notInStock-msg` template text as out-of-stock.
    """
    items: list[dict[str, Any]] = []
    gross_sum = 0.0
    disc_sum = 0.0

    for m_art in _ARTICLE_RE.finditer(raw_html):
        attrs_raw, body = m_art.group(1), m_art.group(2)
        attrs = dict(_ATTR_RE.findall(attrs_raw))
        cls = attrs.get("class", "")
        if "miglog-prod" not in cls:
            continue

        sku = (attrs.get("data-product-code") or "").strip()
        try:
            qty = float(attrs.get("data-entry-qty") or 1.0)
        except ValueError:
            qty = 1.0
        if qty <= 0:
            qty = 1.0

        name = ""
        m_name = _NAME_LINK_RE.search(body)
        if m_name:
            link_attrs = dict(_ATTR_RE.findall(m_name.group(1)))
            if not sku:
                sku = (link_attrs.get("data-product-code") or "").strip()
            raw_title = link_attrs.get("title") or _TAG_RE.sub(" ", m_name.group(2))
            name = sanitize_text(html_lib.unescape(raw_title), 120)

        if not sku and not name:
            continue

        m_prize = _TOTAL_PRIZE_RE.search(body)
        gross_total = _extract_first_float(m_prize.group(1)) if m_prize else None
        m_disc = _TOTAL_DISC_RE.search(body)
        raw_disc = _extract_first_float(m_disc.group(1)) if m_disc else None
        discount_nis = round(abs(raw_disc), 2) if raw_disc is not None and abs(raw_disc) > 0 else 0.0

        net_total: float | None = None
        unit_price: float | None = None
        net_unit_price: float | None = None
        if gross_total is not None:
            gross_total = round(gross_total, 2)
            net_total = round(max(0.0, gross_total - discount_nis), 2)
            unit_price = round(gross_total / qty, 2)
            net_unit_price = round(net_total / qty, 2)
            gross_sum += gross_total
            disc_sum += discount_nis

        selling_method = "weight" if "by_weight" in cls.lower() else "unit"
        inferred_bc = infer_barcode_from_shufersal_sku(sku, selling_method=selling_method)
        priv_label_chain = is_store_private_label_barcode(inferred_bc) if inferred_bc else None
        is_oos = ("notinstock" in cls.lower()) or ("not-in-stock" in cls.lower())

        entry: dict[str, Any] = {
            "sku": sku,
            "name": name or sku,
            "quantity": qty,
            "selling_method": selling_method,
        }
        if is_oos:
            entry["oos"] = True
        if inferred_bc:
            entry["barcode"] = inferred_bc
        if priv_label_chain:
            entry["is_private_label"] = True
        if gross_total is not None:
            entry["gross_total_nis"] = gross_total
            entry["unit_price_nis"] = unit_price
            entry["net_total_nis"] = net_total
            entry["net_unit_price_nis"] = net_unit_price
        if discount_nis > 0:
            entry["discount_nis"] = discount_nis
        items.append(entry)

    # Parse official promo-inclusive cart total and total savings
    official_total: float | None = None
    m_tot = _SUMMARY_TOTAL_RE.search(raw_html)
    if m_tot:
        official_total = _extract_first_float(m_tot.group(1))
    if official_total is None:
        m_tot_fb = _SUMMARY_TOTAL_FALLBACK_RE.search(raw_html)
        if m_tot_fb:
            official_total = _extract_first_float(m_tot_fb.group(1))

    total_savings: float | None = None
    m_sav = _DISCOUNT_BOTTOM_RE.search(raw_html)
    if m_sav:
        val = _extract_first_float(m_sav.group(1))
        if val is not None:
            total_savings = round(abs(val), 2)
    if total_savings is None and disc_sum > 0:
        total_savings = round(disc_sum, 2)

    m_cnt = _SUMMARY_ITEMNUM_RE.search(raw_html)
    reported_count = int(m_cnt.group(1)) if m_cnt else len(items)

    has_empty_marker = "miglog-cart-noprod" in raw_html
    no_shipping_info = "notShippingInfo" in raw_html
    includes_delivery_label = "כולל דמי משלוח" in raw_html
    session_likely_expired = (len(items) == 0 and has_empty_marker and no_shipping_info)

    goods_gross = round(gross_sum, 2)
    goods_net = round(max(0.0, gross_sum - disc_sum), 2)
    inferred_delivery: float | None = None
    delivered_official_total: float | None = None
    if official_total is not None and items:
        diff = round(official_total - goods_net, 2)
        if 0.0 < diff <= 80.0:
            inferred_delivery = diff
            delivered_official_total = round(official_total, 2)
        elif diff == 0.0 and includes_delivery_label and not no_shipping_info:
            inferred_delivery = 0.0
            delivered_official_total = round(official_total, 2)
    elif official_total is not None and not items:
        delivered_official_total = round(official_total, 2)

    out: dict[str, Any] = {
        "item_count": len(items),
        "reported_item_count": reported_count,
        "items": items,
        "goods_gross_nis": goods_gross,
        "goods_net_nis": goods_net,
        "total_savings_nis": total_savings if total_savings is not None else round(disc_sum, 2),
        "cart_summary_total_nis": round(official_total, 2) if official_total is not None else None,
        "official_total_with_delivery_nis": delivered_official_total,
        "inferred_delivery_fee_nis": inferred_delivery,
        "session_likely_expired": session_likely_expired,
    }
    return out


class ShufersalProvider(GroceryProvider):
    chain_id = ChainId.SHUFERSAL
    display_name = "שופרסל אונליין"
    capabilities = ChainCapabilities(
        catalog_api=True,
        barcode_lookup=True,
        cart_api=True,
        cart_read_api=True,
        browser_manifest=True,
        notes=(
            "Public /online/he/search/results returns exact SAP Hybris SKU codes (e.g. P_42411), "
            "live prices, pricePerUnit, and stock. Authenticated cart sync uses session Cookie + CSRFToken."
        ),
    )

    def __init__(self, config: GroceriesConfig, sessions: SessionStore) -> None:
        self._cfg = config
        self._sessions = sessions

    def _public_headers(self) -> dict[str, str]:
        return {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{BASE_URL}/online/he/",
        }

    def _auth_session(self) -> dict[str, str] | None:
        sess = self._sessions.load(self.chain_id.value)
        if not sess:
            return None
        cookie = str(sess.get("cookie") or "").strip()
        csrf = str(sess.get("csrf_token") or "").strip()
        if not cookie or not csrf:
            return None
        return {"cookie": cookie, "csrf_token": csrf}

    async def status(self) -> ChainStatus:
        auth = self._auth_session()
        if not auth:
            return ChainStatus(
                chain=self.chain_id,
                display_name=self.display_name,
                authenticated=False,
                store_context="online/he",
                capabilities=self.capabilities,
                auth_hint=(
                    "Catalog search & direct product URLs are ready. For direct cart API sync, call "
                    "grocery_auth(chain='shufersal', action='set_session', "
                    "params={'cookie': '<Cookie>', 'csrf_token': '<CSRFToken>'})."
                ),
            )
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=True,
            store_context="online/he",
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
        search_terms: list[str] = []
        if barcode and barcode.strip():
            bc_clean = barcode.strip()
            search_terms.append(bc_clean)
            # Shufersal indexes historical Israeli `729000...` items under their stripped 5-7 digit code (e.g. `4122270`)
            if bc_clean.startswith("729000") and len(bc_clean) == 13 and bc_clean.isdigit():
                short_code = bc_clean[3:].lstrip("0")
                if 5 <= len(short_code) <= 7 and short_code not in search_terms:
                    search_terms.append(short_code)
        if query and query.strip() and query.strip() not in search_terms:
            search_terms.append(query.strip())
        if not search_terms:
            return []

        by_sku: dict[str, ProductMatch] = {}
        async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
            for term in search_terms:
                try:
                    url = f"{SEARCH_URL}?q={quote(term.strip())}&limit={max(limit * 2, 8)}"
                    resp = await client.get(url, headers=self._public_headers())
                    if resp.status_code != 200:
                        continue
                    results = resp.json().get("results") or []
                    if not results:
                        continue
                    for item in results:
                        price_obj = item.get("price") or {}
                        raw_price = price_obj.get("value")
                        if raw_price is None:
                            continue
                        try:
                            price = float(raw_price)
                        except (TypeError, ValueError):
                            continue
                        code = str(item.get("code") or "").strip()
                        if not code:
                            continue
                        name = sanitize_text(item.get("name"), 120)
                        brand = sanitize_text(item.get("brandName"), 60) or None
                        ppu_obj = item.get("pricePerUnit") or {}
                        ppu = sanitize_text(ppu_obj.get("formattedValue"), 40) or None
                        unit_desc = sanitize_text(item.get("unitDescription"), 40) or None
                        sm_obj = item.get("sellingMethod") or {}
                        sm_code = str(sm_obj.get("code") or "BY_UNIT")
                        selling_method = "weight" if "WEIGHT" in sm_code.upper() else "unit"
                        up_nis, up_base, pack_base, ppu_label = compute_unit_price(
                            round(price, 2),
                            name=name,
                            weight_text=unit_desc,
                            selling_method=selling_method,
                        )
                        purchasable = bool(item.get("purchasable", True))
                        stock_status = str((item.get("stock") or {}).get("stockLevelStatus") or "inStock")
                        available = purchasable and stock_status.lower() != "outofstock"
                        rel_url = str(item.get("url") or f"/online/he/p/{code}")
                        product_url = rel_url if rel_url.startswith("http") else f"{BASE_URL}{rel_url}"
                        # Shufersal code is P_<barcode_digits> (including 5-7 digit short Israeli EANs)
                        inferred_bc = infer_barcode_from_shufersal_sku(code, selling_method=selling_method)
                        is_exact_bc = barcodes_equal(barcode, inferred_bc)
                        score = score_product_match(
                            query or term,
                            name,
                            brand=brand,
                            preferred_brand=preferred_brand,
                            exact_barcode=is_exact_bc,
                            selling_method=selling_method,
                        )
                        cand = ProductMatch(
                            chain=self.chain_id,
                            sku=code,
                            name=f"{name} ({brand})" if brand and brand.lower() not in name.lower() else name,
                            price_nis=round(price, 2),
                            barcode=inferred_bc,
                            brand=brand,
                            price_per_unit=ppu_label or ppu,
                            unit_price_nis=up_nis,
                            unit_price_base=up_base,
                            pack_size_base=pack_base,
                            selling_method=selling_method,
                            available=available,
                            product_url=product_url,
                            match_score=score,
                            extra={"sellingMethodCode": sm_code},
                        )
                        prev = by_sku.get(code)
                        if prev is None or cand.match_score > prev.match_score:
                            by_sku[code] = cand
                    if barcode and any(m.match_score >= 99.0 for m in by_sku.values()):
                        break
                    if by_sku and query and term == query.strip():
                        break
                except Exception:
                    continue
        if not by_sku:
            return []
        return sort_product_matches(list(by_sku.values()))[:limit]

    async def get_cart(self) -> dict[str, Any]:
        auth = self._auth_session()
        if not auth:
            return {
                "chain": self.chain_id.value,
                "supported": True,
                "authenticated": False,
                "items": [],
                "message": "Not authenticated. Configure Shufersal cookie + csrf_token via grocery_auth.",
            }
        headers = self._public_headers()
        headers["Accept"] = "text/html, application/json, */*; q=0.01"
        headers["Cookie"] = auth["cookie"]
        headers["CSRFToken"] = auth["csrf_token"]
        try:
            async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds, follow_redirects=True) as client:
                resp = await client.get(f"{CART_LOAD_URL}?restoreCart=true", headers=headers)
                if resp.status_code != 200:
                    return {
                        "chain": self.chain_id.value,
                        "supported": True,
                        "authenticated": False,
                        "error": f"HTTP {resp.status_code} (session may have expired)",
                    }
                ct = (resp.headers.get("content-type") or "").lower()
                text = resp.text or ""
                if "application/json" in ct or text.lstrip().startswith("{"):
                    data = resp.json()
                    entries = data.get("entries") or []
                    compact = [
                        {
                            "sku": str((e.get("product") or {}).get("code") or ""),
                            "name": sanitize_text((e.get("product") or {}).get("name"), 90),
                            "quantity": e.get("quantity", 1),
                            "gross_total_nis": (e.get("totalPrice") or {}).get("value"),
                            "net_total_nis": (e.get("totalPrice") or {}).get("value"),
                        }
                        for e in entries
                    ]
                    deliv_cost = (data.get("deliveryCost") or {}).get("value")
                    tot_val = (data.get("totalPrice") or {}).get("value")
                    return {
                        "chain": self.chain_id.value,
                        "supported": True,
                        "authenticated": True,
                        "item_count": len(compact),
                        "official_total_with_delivery_nis": tot_val if deliv_cost is not None else None,
                        "inferred_delivery_fee_nis": float(deliv_cost) if isinstance(deliv_cost, (int, float)) else None,
                        "total_nis": tot_val,
                        "items": compact,
                        "cart_url": CART_PAGE_URL,
                    }

                parsed = parse_shufersal_cart_html(text)
                out: dict[str, Any] = {
                    "chain": self.chain_id.value,
                    "supported": True,
                    "authenticated": not parsed["session_likely_expired"],
                    "item_count": parsed["item_count"],
                    "goods_gross_nis": parsed["goods_gross_nis"],
                    "goods_net_nis": parsed["goods_net_nis"],
                    "total_savings_nis": parsed["total_savings_nis"],
                    "official_total_with_delivery_nis": parsed["official_total_with_delivery_nis"],
                    "total_nis": parsed["official_total_with_delivery_nis"],
                    "inferred_delivery_fee_nis": parsed["inferred_delivery_fee_nis"],
                    "items": parsed["items"],
                    "cart_url": CART_PAGE_URL,
                }
                if parsed["session_likely_expired"]:
                    out["session_likely_expired"] = True
                    out["message"] = (
                        "Stored Shufersal session returned an empty anonymous cart (session cookie likely expired). "
                        "If the user has a logged-in Shufersal browser session, extract the cart or refresh cookies via grocery_auth."
                    )
                return out
        except Exception as exc:
            return {"chain": self.chain_id.value, "supported": True, "authenticated": False, "error": str(exc)[:180]}

    async def fill_cart(
        self,
        items: list[CartItemRequest],
        *,
        mode: str = "replace",
    ) -> CartFillResult:
        resolved_by_sku: dict[str, tuple[CartLine, str]] = {}
        failed: list[str] = []

        for req in items:
            sku = (req.sku or "").strip()
            name = sanitize_text(req.name or req.query or sku, 100)
            unit_price = float(req.unit_price_nis) if req.unit_price_nis is not None else 0.0
            sm_code = "BY_WEIGHT" if (req.selling_method == "weight" or req.unit == "kg") else "BY_UNIT"
            product_url = f"{BASE_URL}/online/he/p/{sku}" if sku else CART_PAGE_URL

            if not sku and req.query:
                found = await self.search_products(req.query, limit=1)
                if found:
                    top = found[0]
                    sku = top.sku
                    name = top.name
                    unit_price = top.price_nis
                    product_url = top.product_url or product_url
                    sm_code = str(top.extra.get("sellingMethodCode") or sm_code)
                else:
                    failed.append(req.query)
                    continue
            elif not sku:
                failed.append(name or "unknown_item")
                continue

            if sku in resolved_by_sku:
                existing_ln, existing_sm = resolved_by_sku[sku]
                existing_ln.quantity = round(existing_ln.quantity + req.quantity, 3)
                existing_ln.line_total_nis = round(existing_ln.unit_price_nis * existing_ln.quantity, 2)
                resolved_by_sku[sku] = (existing_ln, existing_sm)
            else:
                line = CartLine(
                    sku=sku,
                    name=name,
                    quantity=req.quantity,
                    unit_price_nis=unit_price,
                    line_total_nis=round(unit_price * req.quantity, 2),
                    product_url=product_url,
                    status="planned",
                    query=(req.query or "").strip() or None,
                )
                resolved_by_sku[sku] = (line, sm_code)

        resolved = list(resolved_by_sku.values())
        auth = self._auth_session()
        warnings: list[str] = []
        lines = [pair[0] for pair in resolved]
        subtotal = round(sum(ln.line_total_nis for ln in lines), 2)

        if auth and resolved:
            if mode == "replace":
                clear_res = await self.clear_cart()
                if not clear_res.get("ok"):
                    warnings.append("Could not clear existing Shufersal cart before replace; items may merge.")
            headers = self._public_headers()
            headers["Cookie"] = auth["cookie"]
            headers["CSRFToken"] = auth["csrf_token"]
            headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
            headers["Origin"] = BASE_URL

            added_count = 0
            sem = asyncio.Semaphore(3)

            async def _add_one(client: httpx.AsyncClient, ln: CartLine, sm_code: str) -> None:
                nonlocal added_count
                async with sem:
                    payload = {
                        "productCodePost": ln.sku,
                        "qty": f"{ln.quantity:g}",
                        "sellingMethod": sm_code,
                        "CSRFToken": auth["csrf_token"],
                    }
                    try:
                        r = await client.post(CART_ADD_URL, data=payload, headers=headers)
                        if r.status_code in (200, 201):
                            ln.status = "added"
                            added_count += 1
                        else:
                            ln.status = "failed"
                            ln.note = f"HTTP {r.status_code}"
                            failed.append(f"{ln.name} ({ln.sku})")
                    except Exception as exc:
                        ln.status = "failed"
                        ln.note = str(exc)[:80]
                        failed.append(f"{ln.name} ({ln.sku})")

            async with httpx.AsyncClient(timeout=self._cfg.http_timeout_seconds) as client:
                await asyncio.gather(*(_add_one(client, ln, sm) for ln, sm in resolved))

            if added_count > 0:
                sync_mode = "api_synced" if added_count == len(resolved) else "partial_api_sync"
                return CartFillResult(
                    chain=self.chain_id,
                    display_name=self.display_name,
                    mode=sync_mode,
                    synced_to_store=True,
                    lines=lines,
                    failed_items=failed,
                    estimated_subtotal_nis=subtotal,
                    checkout_url=CHECKOUT_URL,
                    cart_url=CART_PAGE_URL,
                    browser_handoff_steps=[
                        f"Open {CART_PAGE_URL} to review {added_count} added items, choose delivery slot, and pay."
                    ],
                    warnings=warnings,
                )
            warnings.append("Shufersal API cart add failed (session/CSRF may be expired); returning direct product URLs.")
        else:
            warnings.append(
                "Shufersal session not configured (cookie + csrf_token). "
                "Use the direct product URLs below (zero search needed) or configure session via grocery_auth."
            )

        steps = [
            f"Ensure logged into {BASE_URL}/online/he/ in browser.",
            *[f"Open {ln.product_url} and add qty {ln.quantity:g} ({ln.name})" for ln in lines],
            f"Open {CART_PAGE_URL} and STOP before payment.",
        ]
        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="browser_handoff",
            synced_to_store=False,
            lines=lines,
            failed_items=failed,
            estimated_subtotal_nis=subtotal,
            checkout_url=CHECKOUT_URL,
            cart_url=CART_PAGE_URL,
            browser_handoff_steps=steps,
            warnings=warnings,
        )

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "set_session":
            cookie = str(params.get("cookie") or "").strip()
            csrf_token = str(params.get("csrf_token") or "").strip()
            if not cookie or not csrf_token:
                return {"chain": self.chain_id.value, "ok": False, "message": "cookie and csrf_token are required."}
            self._sessions.save(self.chain_id.value, {"cookie": cookie, "csrf_token": csrf_token})
            return {"chain": self.chain_id.value, "ok": True, "message": "Shufersal session saved (0600 permissions)."}
        if action == "clear":
            cleared = self._sessions.clear(self.chain_id.value)
            return {"chain": self.chain_id.value, "ok": True, "cleared": cleared}
        return await super().auth_action(action, params)
