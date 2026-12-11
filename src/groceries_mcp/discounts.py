"""Local persistent club-discount cache backed directly by fid-mcp's localhost REST API.

Eliminates slow, token-heavy LLM subagent delegations to `shopping` during grocery runs:
- Warm lookups read from `~/.local/state/groceries-mcp/club_discounts_cache.json` (< 1 ms, 0 LLM tokens).
- Automatically refreshes when TTL expires (default 6h) or when `~/.local/share/fid-mcp/fid.db`
  is updated by the nightly `fid-sync.timer` (~450 ms for all 17 chains via socket-activated `fid-serve`).
- Enforces strict `resolved_merchants` validation so fuzzy fallbacks (unrelated merchants) are never cached.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .observability import SpanTimer, TraceLogger

# Canonical chain_id -> Hebrew merchant query for fid-mcp `/v1/compare`
CHAIN_FID_QUERIES: dict[str, str] = {
    # 10 supermarkets
    "rami_levy": "רמי לוי",
    "shufersal": "שופרסל",
    "tiv_taam": "טיב טעם",
    "wolt_market": "וולט",
    "victory": "ויקטורי",
    "yochananof": "יוחננוף",
    "freshmarket": "פרשמרקט",
    "super_yuda": "סופר יודה",
    "carrefour": "קרפור",
    "hazi_hinam": "חצי חינם",
    # 7 specialty produce chains
    "freshuk": "פרשוק",
    "adon_leon": "אדון ליאון",
    "noy_hasade": "נוי השדה",
    "meshek_meller": "משק מלר",
    "tzahile": "צחילה",
    "carmella": "כרמלה",
    "shookit": "שוקיט",
}

# Lexical verification tokens per chain when fid-mcp returns direct_offer deals with empty resolved_merchants
CHAIN_FID_TOKENS: dict[str, tuple[str, ...]] = {
    "rami_levy": ("רמי לוי", "rami levy"),
    "shufersal": ("שופרסל", "shufersal"),
    "tiv_taam": ("טיב טעם", "tiv taam"),
    "wolt_market": ("וולט", "wolt"),
    "victory": ("ויקטורי", "victory"),
    "yochananof": ("יוחננוף", "yochananof"),
    "freshmarket": ("פרשמרקט", "freshmarket"),
    "super_yuda": ("סופר יודה", "super yuda"),
    "carrefour": ("קרפור", "carrefour"),
    "hazi_hinam": ("חצי חינם", "hazi hinam"),
    "freshuk": ("פרשוק", "freshuk"),
    "adon_leon": ("אדון ליאון", "אדון לאון", "adon leon"),
    "noy_hasade": ("נוי השדה", "noy hasade"),
    "meshek_meller": ("משק מלר", "meshek meller"),
    "tzahile": ("צחילה", "צחיל'ה", "tzahile"),
    "carmella": ("כרמלה", "carmella"),
    "shookit": ("שוקיט", "shookit"),
}

_FIXED_BUNDLE_KEYWORDS = ("מארז", "סלי פירות", "סל פירות", "קופסת ", "חבילת מתנה")
_IN_STORE_ONLY_PHRASES = ("למימוש בסניפים", "בסניפי הרשת בלבד", "לסניפי ")
_ONLINE_ALLOW_PHRASES = ("אונליין", "באתר", "משלוח", "online")


def _is_in_store_only_offer(offer: dict[str, Any]) -> bool:
    """True when an offer tagged channel='both' explicitly states branch-only redemption in Hebrew."""
    ch = str(offer.get("channel") or "both").lower()
    if ch == "in_store":
        return True
    text = f"{offer.get('title') or ''} {offer.get('terms_summary') or ''}".lower()
    if any(p in text for p in _IN_STORE_ONLY_PHRASES) and not any(a in text for a in _ONLINE_ALLOW_PHRASES):
        return True
    return False


@dataclass(frozen=True)
class ChainDiscountQuote:
    chain: str
    channel: str
    club_id: str
    club_name: str
    title: str
    benefit_type: str | None
    discount_pct: float | None
    discount_nis: float
    min_spend_nis: float | None
    max_discount_nis: float | None
    double_discount_allowed: bool | None
    is_fixed_bundle: bool
    terms_summary: str | None
    source: str = "fid_cache"


def _read_fid_api_token(env_path: Path) -> str:
    env_tok = os.environ.get("FID_API_TOKEN", "").strip()
    if env_tok:
        return env_tok
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("FID_API_TOKEN="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            pass
    return ""


def _is_fixed_bundle_offer(offer: dict[str, Any]) -> bool:
    title = str(offer.get("title") or "").lower()
    btype = str(offer.get("benefit_type") or "").lower()
    if btype in ("voucher", "gift_card", "standing_discount", "cashback", "coupon"):
        return any(kw in title for kw in _FIXED_BUNDLE_KEYWORDS)
    return any(kw in title for kw in _FIXED_BUNDLE_KEYWORDS)


def compute_offer_savings_nis(offer: dict[str, Any], purchase_amount_nis: float) -> tuple[float, float | None]:
    """Deterministically calculate (savings_nis, effective_pct) for an offer at a given basket total.

    Respects `min_spend_nis`, `max_discount_nis`, `discount_percent`, fixed voucher denominations
    (`original_price_nis` / `club_price_nis`), and fixed-bundle flags (which return 0 cart savings
    so they are surfaced as notes rather than subtracted from a custom cart).
    """
    if purchase_amount_nis <= 0 or _is_fixed_bundle_offer(offer):
        return 0.0, None

    min_spend = offer.get("min_spend_nis")
    if isinstance(min_spend, (int, float)) and min_spend > 0 and purchase_amount_nis < float(min_spend):
        return 0.0, None

    disc_pct = offer.get("discount_percent")
    disc_amt = offer.get("discount_amount_nis")
    orig_price = offer.get("original_price_nis")
    club_price = offer.get("club_price_nis")
    max_disc = offer.get("max_discount_nis")

    savings = 0.0
    # Case 1: Fixed-denomination voucher (e.g. 500 NIS voucher for 475 NIS, or 200 NIS for 185 NIS)
    if (
        isinstance(orig_price, (int, float))
        and isinstance(club_price, (int, float))
        and float(orig_price) > float(club_price) > 0
    ):
        face_val = float(orig_price)
        per_voucher_save = face_val - float(club_price)
        title_l = str(offer.get("title") or "").lower()
        # One-off card perks / deep-discount single coupons (>= 25% off, e.g. Wolt 25 NIS for 100 NIS)
        # can only be redeemed ONCE per order, unlike standard 5–15% supermarket gift vouchers.
        is_single_use_perk = (
            any(k in title_l for k in ("הטבת", "קופון", "premium", "פרימיום", "מתנה", "חד פעמי", "חד-פעמי"))
            or (per_voucher_save / face_val) >= 0.25
        )
        if purchase_amount_nis >= face_val:
            count = 1 if is_single_use_perk else int(purchase_amount_nis // face_val)
            savings = count * per_voucher_save
        elif isinstance(disc_pct, (int, float)) and float(disc_pct) > 0 and str(offer.get("kind") or "") == "two_hop_instrument":
            savings = purchase_amount_nis * (float(disc_pct) / 100.0)
        else:
            # Basket smaller than a single fixed-denomination voucher -> cannot apply cleanly to this subtotal
            savings = 0.0
    # Case 2: Percentage discount (e.g. Behatsdaa 20% reloadable/voucher up to 1,500 NIS)
    elif isinstance(disc_pct, (int, float)) and float(disc_pct) > 0:
        savings = purchase_amount_nis * (float(disc_pct) / 100.0)
    # Case 3: Flat NIS off
    elif isinstance(disc_amt, (int, float)) and float(disc_amt) > 0:
        savings = min(float(disc_amt), purchase_amount_nis)

    if isinstance(max_disc, (int, float)) and float(max_disc) > 0:
        savings = min(savings, float(max_disc))

    savings = round(max(0.0, min(savings, purchase_amount_nis)), 2)
    eff_pct = round((savings / purchase_amount_nis) * 100.0, 1) if savings > 0 and purchase_amount_nis > 0 else None
    return savings, eff_pct


class DiscountCache:
    """Persistent, fid.db-mtime-aware club discount cache for all grocery & produce chains."""

    def __init__(
        self,
        *,
        cache_path: Path,
        fid_api_url: str = "http://127.0.0.1:8765",
        fid_env_path: Path | None = None,
        fid_db_path: Path | None = None,
        ttl_seconds: float = 21600.0,  # 6 hours
        enabled: bool = True,
        tracer: TraceLogger | None = None,
    ) -> None:
        self.cache_path = cache_path
        self.fid_api_url = fid_api_url.rstrip("/")
        self.fid_env_path = fid_env_path or (Path.home() / ".config" / "fid-mcp" / "env")
        self.fid_db_path = fid_db_path or (Path.home() / ".local" / "share" / "fid-mcp" / "fid.db")
        self.ttl_seconds = ttl_seconds
        self.enabled = enabled
        self.tracer = tracer
        self._lock = asyncio.Lock()
        self._mem_cache: dict[str, Any] | None = None

    def _current_fid_db_mtime(self) -> float | None:
        try:
            if self.fid_db_path.exists():
                return self.fid_db_path.stat().st_mtime
        except OSError:
            pass
        return None

    def _load_disk_cache(self) -> dict[str, Any] | None:
        if self._mem_cache is not None:
            return self._mem_cache
        if not self.cache_path.exists():
            return None
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "chains" in data:
                self._mem_cache = data
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return None

    def _save_disk_cache(self, payload: dict[str, Any]) -> None:
        self._mem_cache = payload
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = self.cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.chmod(tmp, 0o600)
            tmp.replace(self.cache_path)
        except OSError:
            pass

    def _is_fresh(self, data: dict[str, Any] | None) -> bool:
        if not data:
            return False
        gen_at = float(data.get("generated_at_epoch") or 0.0)
        if (time.time() - gen_at) >= self.ttl_seconds:
            return False
        cur_mtime = self._current_fid_db_mtime()
        cached_mtime = data.get("fid_db_mtime")
        if cur_mtime is not None and cached_mtime is not None and cur_mtime > float(cached_mtime) + 1.0:
            # fid-sync.timer updated fid.db since this cache was generated!
            return False
        return True

    def _extract_valid_offers(
        self,
        raw_response: dict[str, Any],
        *,
        chain_id: str | None = None,
        requested_channel: str | None = None,
    ) -> list[dict[str, Any]]:
        """Keep ONLY offers whose merchant strictly resolved in fid-mcp (or lexically verified direct_offers)."""
        resolved = raw_response.get("resolved_merchants") or []
        valid_ids = {str(m.get("id") or "") for m in resolved if isinstance(m, dict) and m.get("id")}
        verify_tokens = CHAIN_FID_TOKENS.get(chain_id or "", ()) if not valid_ids else ()
        if not valid_ids and not verify_tokens:
            return []

        raw_offers: list[dict[str, Any]] = []
        if isinstance(raw_response.get("best_deal"), dict):
            raw_offers.append(raw_response["best_deal"])
        for key in ("my_wallet_deals", "wallet_deals", "deals", "offers"):
            seq = raw_response.get(key)
            if isinstance(seq, list):
                for item in seq:
                    if isinstance(item, dict):
                        raw_offers.append(item)

        seen_ids: set[str] = set()
        cleaned: list[dict[str, Any]] = []
        for off in raw_offers:
            oid = str(off.get("id") or "")
            if oid and oid in seen_ids:
                continue
            mid = str(off.get("merchant_id") or "")
            if valid_ids:
                if mid and mid not in valid_ids:
                    continue
            else:
                # Merchant wasn't in fid-mcp's merchant table (e.g. Shookit): require strict lexical match
                # on a real scraped direct_offer so unrelated fuzzy fallbacks are never cached.
                if str(off.get("kind") or "") != "direct_offer":
                    continue
                haystack = f"{off.get('title') or ''} {off.get('merchant_name_he') or ''}".lower()
                if not any(tok in haystack for tok in verify_tokens):
                    continue
            if off.get("in_user_wallet") is False:
                continue
            # Only trust real scraped direct offers for groceries (skip synthetic multi-brand retail gift-card estimates)
            if str(off.get("kind") or "") == "two_hop_instrument":
                continue
            if requested_channel == "online" and _is_in_store_only_offer(off):
                continue
            if oid:
                seen_ids.add(oid)
            cleaned.append(
                {
                    "id": oid,
                    "kind": off.get("kind"),
                    "club_id": off.get("club_id"),
                    "club_name_he": off.get("club_name_he") or off.get("club_name_en") or off.get("club_id"),
                    "club_name_en": off.get("club_name_en"),
                    "title": off.get("title"),
                    "merchant_id": mid,
                    "merchant_name_he": off.get("merchant_name_he"),
                    "benefit_type": off.get("benefit_type"),
                    "channel": off.get("channel") or "both",
                    "original_price_nis": off.get("original_price_nis"),
                    "club_price_nis": off.get("club_price_nis"),
                    "discount_percent": off.get("discount_percent"),
                    "discount_amount_nis": off.get("discount_amount_nis"),
                    "min_spend_nis": off.get("min_spend_nis"),
                    "max_discount_nis": off.get("max_discount_nis"),
                    "double_discount_allowed": off.get("double_discount_allowed"),
                    "is_fixed_bundle": _is_fixed_bundle_offer(off),
                    "terms_summary": str(off.get("terms_summary") or "")[:240] or None,
                }
            )
            if len(cleaned) >= 5:
                break
        return cleaned

    async def refresh(self, *, trace_id: str | None = None) -> dict[str, Any]:
        """Fetch fresh club discounts for all 17 chains from fid-mcp REST API and persist to disk."""
        timer = SpanTimer()
        token = _read_fid_api_token(self.fid_env_path)
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        async with httpx.AsyncClient(
            base_url=self.fid_api_url,
            headers=headers,
            timeout=15.0,
        ) as client:
            wallet_clubs: list[str] = []
            try:
                w_resp = await client.get("/v1/wallet")
                if w_resp.status_code == 200:
                    wallet_clubs = list((w_resp.json() or {}).get("club_ids") or [])
            except Exception:
                pass

            # Query fid-serve sequentially (localhost ~15ms/req, avoids SQLite thread contention in fid-serve)
            sem = asyncio.Semaphore(1)

            async def _fetch_one(cid: str, query: str, channel: str) -> tuple[str, str, list[dict[str, Any]]]:
                async with sem:
                    try:
                        resp = await client.get(
                            "/v1/compare",
                            params={"merchant": query, "amount": 500.0, "channel": channel},
                        )
                        if resp.status_code != 200:
                            return cid, channel, []
                        return cid, channel, self._extract_valid_offers(
                            resp.json(),
                            chain_id=cid,
                            requested_channel=channel,
                        )
                    except Exception:
                        return cid, channel, []

            tasks = [
                _fetch_one(cid, query, ch)
                for cid, query in CHAIN_FID_QUERIES.items()
                for ch in ("online", "in_store")
            ]
            results = await asyncio.gather(*tasks)

        chains_map: dict[str, dict[str, list[dict[str, Any]]]] = {
            cid: {"online": [], "in_store": []} for cid in CHAIN_FID_QUERIES
        }
        for cid, ch, offers in results:
            chains_map[cid][ch] = offers

        payload = {
            "generated_at_epoch": time.time(),
            "fid_db_mtime": self._current_fid_db_mtime(),
            "wallet_clubs": wallet_clubs,
            "chains": chains_map,
        }
        self._save_disk_cache(payload)
        if self.tracer:
            matched_online = sum(1 for v in chains_map.values() if v.get("online"))
            self.tracer.log(
                "discounts.refresh",
                trace_id=trace_id,
                duration_ms=timer.elapsed_ms,
                wallet_clubs=wallet_clubs,
                chains_with_online_deals=matched_online,
            )
        return payload

    async def get_snapshot(
        self,
        *,
        force_refresh: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """Return fresh cached discount snapshot (refreshing via fid-mcp if stale or forced)."""
        if not self.enabled:
            return {"chains": {}, "wallet_clubs": [], "stale": False}

        cached = self._load_disk_cache()
        if not force_refresh and self._is_fresh(cached):
            return cached  # type: ignore[return-value]

        async with self._lock:
            cached = self._load_disk_cache()
            if not force_refresh and self._is_fresh(cached):
                return cached  # type: ignore[return-value]
            try:
                return await self.refresh(trace_id=trace_id)
            except Exception as exc:
                if self.tracer:
                    self.tracer.log(
                        "discounts.refresh_error",
                        trace_id=trace_id,
                        error=str(exc)[:200],
                    )
                if cached:
                    return {**cached, "stale": True}
                return {"chains": {}, "wallet_clubs": [], "stale": True}

    def best_quote_from_snapshot(
        self,
        snapshot: dict[str, Any],
        chain: str,
        *,
        purchase_amount_nis: float,
        channel: str = "online",
    ) -> ChainDiscountQuote | None:
        """Select the highest-savings valid offer for `(chain, purchase_amount_nis, channel)`."""
        ch_key = "in_store" if channel == "in_store" else "online"
        chain_data = (snapshot.get("chains") or {}).get(chain) or {}
        offers = chain_data.get(ch_key) or []
        if not offers:
            return None

        best_quote: ChainDiscountQuote | None = None
        fallback_bundle: ChainDiscountQuote | None = None

        for off in offers:
            if ch_key == "online" and _is_in_store_only_offer(off):
                continue
            is_bundle = bool(off.get("is_fixed_bundle"))
            savings, eff_pct = compute_offer_savings_nis(off, purchase_amount_nis)
            quote = ChainDiscountQuote(
                chain=chain,
                channel=str(off.get("channel") or ch_key),
                club_id=str(off.get("club_id") or ""),
                club_name=str(off.get("club_name_he") or off.get("club_name_en") or off.get("club_id") or ""),
                title=str(off.get("title") or ""),
                benefit_type=off.get("benefit_type"),
                discount_pct=eff_pct if savings > 0 else (
                    float(off["discount_percent"]) if isinstance(off.get("discount_percent"), (int, float)) else None
                ),
                discount_nis=savings,
                min_spend_nis=float(off["min_spend_nis"]) if isinstance(off.get("min_spend_nis"), (int, float)) else None,
                max_discount_nis=float(off["max_discount_nis"]) if isinstance(off.get("max_discount_nis"), (int, float)) else None,
                double_discount_allowed=off.get("double_discount_allowed"),
                is_fixed_bundle=is_bundle,
                terms_summary=off.get("terms_summary"),
            )
            if is_bundle:
                if fallback_bundle is None:
                    fallback_bundle = quote
                continue
            if best_quote is None or quote.discount_nis > best_quote.discount_nis:
                best_quote = quote

        # If a fixed-denomination voucher (e.g. 500 NIS Rami Levy voucher) didn't fit a smaller subtotal,
        # still return it with discount_nis=0 so the user sees the voucher threshold transparently.
        if best_quote is not None:
            return best_quote
        return fallback_bundle
