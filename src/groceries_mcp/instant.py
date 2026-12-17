"""Instant grocery delivery discovery & comparison engine for Israel.

Compares live real-time prices, ETAs, delivery fees, service fees, minimum orders,
Wolt+ savings, promotions, and club discounts across:
  1. Wolt ecosystem (Wolt Market + nearby live supermarkets, minimarkets, convenience
     stores, and greengrocers: AM:PM, Shufersal, Tiv Taam, Rami Levy BaShchuna,
     Super Yuda, Victory, Carrefour, SPAR, Machsanei HaShuk, Noy HaSade, etc.)
  2. Yango Deli (direct live dark-store API with ETA, depot status, promos & Cibus)
  3. Direct Express / Same-Day platforms (Tiv Taam 2h Express, Super Yuda Express,
     Noy HaSade Same-Day Produce, Good Pharm) — enabling Wolt vs Direct markup analysis
  4. Optional Scheduled Supermarket benchmark (Rami Levy / Shufersal Online) to show
     the exact "Instant Convenience Premium".
"""

from __future__ import annotations

import asyncio
import html
import math
import re
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from .adapters.base import (
    DEFAULT_UA,
    barcodes_equal,
    build_substitute_queries,
    compute_unit_price,
    detect_specified_brand,
    is_store_private_label_barcode,
    normalize_search_query,
    produce_singular_query,
    score_product_match,
)
from .config import GroceriesConfig
from .discounts import DiscountCache
from .models import ChainId
from .observability import SpanTimer, TraceLogger
from .parser import check_dietary_warning, parse_grocery_line
from .preferences import GroceryMemory
from .security import sanitize_text

WOLT_CONSUMER_API = "https://consumer-api.wolt.com"
YANGO_DELI_BASE = "https://deli.yango.com"
GOOD_PHARM_STORE_API = "https://goodpharm.co.il/wp-json/wc/store/v1/products"

# Supported Israeli cities -> (lat, lon, hebrew_name, english_name)
ISRAELI_CITIES: dict[str, tuple[float, float, str, str]] = {
    "givatayim": (32.0722, 34.8125, "גבעתיים", "Givatayim"),
    "גבעתיים": (32.0722, 34.8125, "גבעתיים", "Givatayim"),
    "tel aviv": (32.0853, 34.7818, "תל אביב", "Tel Aviv"),
    "tel-aviv": (32.0853, 34.7818, "תל אביב", "Tel Aviv"),
    "תל אביב": (32.0853, 34.7818, "תל אביב", "Tel Aviv"),
    "תל אביב יפו": (32.0853, 34.7818, "תל אביב", "Tel Aviv"),
    "ramat gan": (32.0684, 34.8248, "רמת גן", "Ramat Gan"),
    "רמת גן": (32.0684, 34.8248, "רמת גן", "Ramat Gan"),
    "herzliya": (32.1624, 34.8447, "הרצליה", "Herzliya"),
    "הרצליה": (32.1624, 34.8447, "הרצליה", "Herzliya"),
    "raanana": (32.1848, 34.8713, "רעננה", "Ra'anana"),
    "ra'anana": (32.1848, 34.8713, "רעננה", "Ra'anana"),
    "רעננה": (32.1848, 34.8713, "רעננה", "Ra'anana"),
    "kfar saba": (32.1780, 34.9066, "כפר סבא", "Kfar Saba"),
    "כפר סבא": (32.1780, 34.9066, "כפר סבא", "Kfar Saba"),
    "petah tikva": (32.0840, 34.8878, "פתח תקווה", "Petah Tikva"),
    "פתח תקווה": (32.0840, 34.8878, "פתח תקווה", "Petah Tikva"),
    "rishon lezion": (31.9730, 34.7925, "ראשון לציון", "Rishon LeZion"),
    "ראשון לציון": (31.9730, 34.7925, "ראשון לציון", "Rishon LeZion"),
    "holon": (32.0158, 34.7874, "חולון", "Holon"),
    "חולון": (32.0158, 34.7874, "חולון", "Holon"),
    "bat yam": (32.0238, 34.7519, "בת ים", "Bat Yam"),
    "בת ים": (32.0238, 34.7519, "בת ים", "Bat Yam"),
    "haifa": (32.7940, 34.9896, "חיפה", "Haifa"),
    "חיפה": (32.7940, 34.9896, "חיפה", "Haifa"),
    "jerusalem": (31.7683, 35.2137, "ירושלים", "Jerusalem"),
    "ירושלים": (31.7683, 35.2137, "ירושלים", "Jerusalem"),
    "netanya": (32.3215, 34.8532, "נתניה", "Netanya"),
    "נתניה": (32.3215, 34.8532, "נתניה", "Netanya"),
    "modiin": (31.8903, 35.0104, "מודיעין", "Modi'in"),
    "מודיעין": (31.8903, 35.0104, "מודיעין", "Modi'in"),
    "beer sheva": (31.2530, 34.7915, "באר שבע", "Be'er Sheva"),
    "באר שבע": (31.2530, 34.7915, "באר שבע", "Be'er Sheva"),
}

# Brand classification rules for Wolt retail grocery venues
# tuple: (brand_key, display_label, venue_type, priority_rank, patterns)
WOLT_BRAND_RULES: list[tuple[str, str, str, int, tuple[str, ...]]] = [
    ("wolt_market", "Wolt Market", "dark_store", 1, ("wolt-market", "וולט מרקט", "wolt market")),
    ("ampm", "am:pm", "convenience", 2, ("ampm", "am:pm", "am pm")),
    ("shufersal", "שופרסל", "supermarket", 3, ("shufersal", "שופרסל")),
    ("tiv_taam", "טיב טעם", "supermarket", 4, ("tiv-taam", "טיב טעם")),
    ("rami_levy", "רמי לוי בשכונה", "supermarket", 5, ("rami-levy", "רמי לוי")),
    ("super_yuda", "סופר יודה", "supermarket", 6, ("super-yuda", "סופר יודה")),
    ("carrefour", "קרפור", "supermarket", 7, ("carrefour", "קרפור")),
    ("victory", "ויקטורי", "supermarket", 8, ("victory", "ויקטורי")),
    ("spar", "SPAR", "supermarket", 9, ("spar-", "ספאר")),
    ("machsanei_hashuk", "מחסני השוק", "supermarket", 10, ("machsanei-hashuk", "מחסני השוק")),
    ("freshmarket", "פרשמרקט", "supermarket", 11, ("freshmarket", "פרשמרקט")),
    ("keshet", "קשת טעמים", "supermarket", 12, ("keshet", "קשת טעמים")),
    ("eden_teva", "עדן טבע מרקט", "supermarket", 13, ("eden-teva", "עדן טבע")),
    ("teva_castel", "טבע קסטל", "supermarket", 14, ("teva-castel", "טבע קסטל")),
    ("city_market", "סיטי מרקט", "convenience", 15, ("city-market", "syty-mrqt", "סיטי מרקט")),
    ("alma_market", "אלמה מרקט", "convenience", 16, ("alma-market", "אלמה מרקט")),
    ("hamakolet", "המכולת", "convenience", 17, ("hamakolet", "המכולת")),
    ("yellow", "Yellow", "convenience", 18, ("yellow-", "yellow ")),
    ("good_pharm", "גוד פארם", "pharma", 19, ("good-pharm", "goodpharm", "גוד פארם")),
    ("super_pharm", "סופר-פארם", "pharma", 20, ("super-pharm", "סופר-פארם", "סופר פארם")),
    ("noy_hasade", "נוי השדה", "produce", 21, ("noy-hasade", "נוי השדה")),
    ("adon_leon", "אדון ליאון", "produce", 22, ("adon-leon", "אדון ליאון")),
    ("carmella", "כרמלה", "produce", 23, ("carmella", "כרמלה")),
]

# Non-grocery Wolt venues that carry product_line == "grocery" (bakeries, candy, wine, flowers)
_NON_GROCERY_SLUGS_OR_TAGS = (
    "roladin", "bakehouse", "bakery", "מאפיה", "מאפייה", "עוגה", "עוגות",
    "קונדיטוריה", "שוקולד", "ממתקים", "אלכוהול", "יין", "פיצוחים",
    "פרחים", "גלידה", "קפה", "butcher", "קצביה", "קצבייה", "דגים",
    "tabak", "טבק", "סיגריות", "vape", "גבינות בוטיק",
)

_GROCERY_POSITIVE_TAGS = ("סופרמרקט", "מצרכים", "מכולת", "מינימרקט", "convenience store", "milk", "supermarket")
_PRODUCE_POSITIVE_TAGS = ("ירקות", "פירות")


def resolve_city_coords(
    city: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> tuple[float, float, str]:
    """Resolve coordinates and display city name from user input."""
    if lat is not None and lon is not None:
        return float(lat), float(lon), (city or f"{lat:.4f}, {lon:.4f}").strip()
    key = (city or "תל אביב").strip().lower()
    if key in ISRAELI_CITIES:
        c_lat, c_lon, heb, _eng = ISRAELI_CITIES[key]
        return c_lat, c_lon, heb
    # Partial match fallback
    for k, (c_lat, c_lon, heb, _eng) in ISRAELI_CITIES.items():
        if k in key or key in k:
            return c_lat, c_lon, heb
    return 32.0853, 34.7818, (city or "תל אביב").strip()


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def parse_eta_range(raw: str | None) -> tuple[int | None, int | None]:
    """Parse ETA strings like '15-25', '10–35 דקות', '40-50 דק׳' into (min, max)."""
    if not raw:
        return None, None
    nums = [int(n) for n in re.findall(r"\d+", str(raw))]
    if len(nums) >= 2:
        lo, hi = min(nums[0], nums[1]), max(nums[0], nums[1])
        return lo, hi
    if len(nums) == 1:
        return nums[0], nums[0] + 10
    return None, None


def compute_wolt_fees(
    items_subtotal_nis: float,
    *,
    distance_m: float | None = None,
    pricing_spec: dict[str, Any] | None = None,
    min_order_nis: float | None = 70.0,
    wolt_plus: bool = False,
    wolt_plus_eligible: bool = True,
) -> tuple[float, float, float, float, float]:
    """Compute exact Wolt Israel checkout fees.

    Returns:
        (raw_delivery_fee_nis, effective_delivery_fee_nis, wolt_plus_saved_nis,
         service_fee_nis, small_order_fee_nis)
    """
    spec = pricing_spec or {}
    base_agorot = float(spec.get("base_price") or 1000)
    dist_addon_agorot = 0.0
    if distance_m is not None:
        # Wolt distance_ranges use approximate road distance (~1.25x straight-line)
        route_m = distance_m * 1.25
        dist_ranges = spec.get("distance_ranges") or []
        if dist_ranges:
            for dr in dist_ranges:
                dmin = float(dr.get("min") or 0)
                dmax = float(dr.get("max") or 0)
                if route_m >= dmin and (dmax == 0 or route_m < dmax):
                    dist_addon_agorot = float(dr.get("a") or 0) + float(dr.get("b") or 0) * route_m
                    break
        else:
            # Fallback Wolt Israel distance tiers (~2 NIS per km beyond 1km)
            extra_km = max(0, int(route_m // 1000))
            dist_addon_agorot = min(extra_km * 200.0, 1800.0)

    raw_delivery = round((base_agorot + dist_addon_agorot) / 100.0, 2)

    # Wolt Israel service fee: 5% of pre-discount items, min 1.00 NIS, max 5.90 NIS
    if items_subtotal_nis > 0:
        service_fee = round(min(5.90, max(1.00, items_subtotal_nis * 0.05)), 2)
    else:
        service_fee = 0.0

    # Small order fee below order minimum (typically 70 NIS for Wolt grocery)
    min_ord = float(min_order_nis or 70.0)
    small_order_fee = 0.0
    if 0 < items_subtotal_nis < min_ord:
        small_order_fee = round(min_ord - items_subtotal_nis, 2)

    # Wolt+ waives delivery fee on eligible venues when basket >= min order (70 NIS)
    effective_delivery = raw_delivery
    wolt_plus_saved = 0.0
    if wolt_plus and wolt_plus_eligible and items_subtotal_nis >= min_ord:
        wolt_plus_saved = raw_delivery
        effective_delivery = 0.0

    return raw_delivery, effective_delivery, wolt_plus_saved, service_fee, small_order_fee


# ---------------------------------------------------------------------------
# Pydantic response models
# ---------------------------------------------------------------------------


class InstantVenue(BaseModel):
    venue_id: str
    platform: Literal["wolt", "yango_deli", "direct_express"]
    platform_label: str
    venue_type: Literal["dark_store", "supermarket", "convenience", "produce", "pharma"]
    slug: str
    brand_key: str
    name: str
    address: str | None = None
    eta_min: int | None = None
    eta_max: int | None = None
    eta_label: str | None = None
    is_open: bool = True
    open_status: str | None = None
    rating: float | None = None
    rating_volume: int | None = None
    distance_m: int | None = None
    delivery_fee_nis: float | None = None
    service_fee_note: str | None = None
    min_order_nis: float | None = None
    free_delivery_threshold_nis: float | None = None
    wolt_plus_eligible: bool = False
    zero_markup: bool = False
    cibus_accepted: bool = False
    is_surge: bool = False
    promotions: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    url: str
    direct_chain_id: str | None = None
    priority: int = 50
    pricing_spec: dict[str, Any] = Field(default_factory=dict)


class InstantProductMatch(BaseModel):
    venue_id: str
    platform: str
    sku: str
    name: str
    price_nis: float
    original_price_nis: float | None = None
    discount_label: str | None = None
    barcode: str | None = None
    unit_info: str | None = None
    price_per_unit: str | None = None
    unit_price_nis: float | None = None
    unit_price_base: str | None = None
    pack_size_base: float | None = None
    available: bool = True
    image_url: str | None = None
    product_url: str | None = None
    match_score: float = 0.0


class InstantVenueSummary(BaseModel):
    venue_id: str
    platform: Literal["wolt", "yango_deli", "direct_express"]
    platform_label: str
    venue_type: Literal["dark_store", "supermarket", "convenience", "produce", "pharma"]
    slug: str
    brand_key: str
    name: str
    url: str
    address: str | None = None
    eta_min: int | None = None
    eta_max: int | None = None
    eta_label: str | None = None
    is_open: bool = True
    open_status: str | None = None
    rating: float | None = None
    rating_volume: int | None = None
    distance_m: int | None = None
    wolt_plus_eligible: bool = False
    zero_markup: bool = False
    cibus_accepted: bool = False
    is_surge: bool = False
    promotions: list[str] = Field(default_factory=list)
    direct_chain_id: str | None = None

    matched_count: int = 0
    missing_count: int = 0
    substitute_count: int = 0
    is_complete: bool = False
    coverage_pct: float = 0.0
    missing_items: list[str] = Field(default_factory=list)

    items_subtotal_nis: float = 0.0
    normalized_basket_nis: float | None = None
    imputed_full_basket_nis: float | None = None
    item_promo_savings_nis: float = 0.0

    raw_delivery_fee_nis: float = 0.0
    effective_delivery_fee_nis: float = 0.0
    wolt_plus_saved_nis: float = 0.0
    service_fee_nis: float = 0.0
    small_order_fee_nis: float = 0.0
    min_order_nis: float | None = None
    meets_min_order: bool | None = None
    can_checkout: bool = True
    min_order_gap_nis: float = 0.0
    free_delivery_threshold_nis: float | None = None

    club_name: str | None = None
    club_discount_nis: float = 0.0
    club_discount_pct: float | None = None
    club_offer_title: str | None = None

    grand_total_before_club_nis: float = 0.0
    effective_comparable_before_club_nis: float | None = None
    grand_total_nis: float = 0.0
    effective_comparable_total_nis: float | None = None
    value_score: float = 0.0
    badges: list[str] = Field(default_factory=list)


class InstantResolvedItem(BaseModel):
    raw: str
    query: str
    quantity: float = 1.0
    unit: str = "unit"
    brand_specified: bool = False
    dietary_warning: str | None = None
    cheapest_venue_id: str | None = None
    median_cost_nis: float = 0.0
    matches: dict[str, InstantProductMatch] = Field(default_factory=dict)
    substitutes: dict[str, InstantProductMatch] = Field(default_factory=dict)
    substitute_options: dict[str, list[InstantProductMatch]] = Field(default_factory=dict)
    missing_venues: list[str] = Field(default_factory=list)


class MarkupComparison(BaseModel):
    brand_key: str
    brand_label: str
    wolt_venue_id: str
    wolt_venue_name: str
    direct_venue_id: str
    direct_venue_name: str
    shared_items_count: int
    wolt_items_total_nis: float
    direct_items_total_nis: float
    items_markup_nis: float
    items_markup_pct: float
    wolt_grand_total_nis: float
    direct_grand_total_nis: float
    total_diff_nis: float
    wolt_eta_label: str | None = None
    direct_eta_label: str | None = None
    verdict: str


class InstantComparisonResult(BaseModel):
    city: str
    lat: float
    lon: float
    wolt_plus: bool
    total_items: int
    dietary_warnings: list[str] = Field(default_factory=list)
    best_value_venue_id: str | None = None
    fastest_venue_id: str | None = None
    best_coverage_venue_id: str | None = None
    wolt_vs_yango: dict[str, Any] | None = None
    scheduled_benchmark: dict[str, Any] | None = None
    markup_comparisons: list[MarkupComparison] = Field(default_factory=list)
    venue_summaries: list[InstantVenueSummary] = Field(default_factory=list)
    items: list[InstantResolvedItem] = Field(default_factory=list)
    available_wolt_venues_count: int = 0
    notes: list[str] = Field(default_factory=list)
    duration_ms: float = 0.0


# ---------------------------------------------------------------------------
# Live Platform Clients
# ---------------------------------------------------------------------------


def _classify_wolt_venue(v: dict[str, Any]) -> tuple[str, str, str, int] | None:
    """Classify a Wolt retail venue dict into (brand_key, label, venue_type, priority) or None if non-grocery."""
    if v.get("product_line") != "grocery":
        return None
    slug = str(v.get("slug") or "").lower()
    name = str(v.get("name") or "")
    name_low = name.lower()
    tags = [str(t).lower() for t in (v.get("tags") or []) if t]
    hay = f"{slug} {name_low}"

    # Match known brand rules first
    for bkey, blabel, vtype, prio, patterns in WOLT_BRAND_RULES:
        if any(p in hay for p in patterns):
            return bkey, blabel, vtype, prio

    # Reject bakeries, wine shops, tobacco, candy, etc.
    tag_str = " ".join(tags)
    if any(bad in hay or bad in tag_str for bad in _NON_GROCERY_SLUGS_OR_TAGS):
        return None

    # Accept generic neighborhood supermarkets / minimarkets
    if any(pos in tag_str for pos in _GROCERY_POSITIVE_TAGS):
        vtype = "supermarket" if "סופרמרקט" in tag_str else "convenience"
        return slug, name.split("|")[0].strip(), vtype, 35

    # Accept produce stores
    if any(pos in tag_str for pos in _PRODUCE_POSITIVE_TAGS):
        return slug, name.split("|")[0].strip(), "produce", 40

    return None


class WoltInstantClient:
    """Live multi-venue Wolt grocery discovery, dynamic pricing, and assortment search."""

    def __init__(self, timeout_seconds: float = 12.0, lang: str = "he") -> None:
        self._timeout = timeout_seconds
        self._lang = lang
        self._retail_cache: dict[tuple[float, float], tuple[float, list[InstantVenue]]] = {}
        self._dynamic_cache: dict[tuple[str, float, float], tuple[float, dict[str, Any]]] = {}

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Accept-Language": self._lang,
            "App-Language": self._lang,
            "Platform": "Web",
            "Content-Type": "application/json",
        }

    async def discover_venues(
        self,
        lat: float,
        lon: float,
        *,
        dedupe_brands: bool = True,
        limit: int = 30,
    ) -> list[InstantVenue]:
        """Discover live Wolt grocery venues serving (lat, lon)."""
        key = (round(lat, 3), round(lon, 3))
        now = time.monotonic()
        cached = self._retail_cache.get(key)
        if cached and (now - cached[0]) < 180.0:
            all_venues = cached[1]
        else:
            all_venues = await self._fetch_retail_venues(lat, lon)
            self._retail_cache[key] = (now, all_venues)

        if not dedupe_brands:
            return all_venues[:limit]

        # Deduplicate multiple branches of the same chain (keep online + fastest/closest)
        by_brand: dict[str, InstantVenue] = {}
        for v in all_venues:
            prev = by_brand.get(v.brand_key)
            if prev is None:
                by_brand[v.brand_key] = v
                continue
            prev_score = (0 if prev.is_open else 1, prev.distance_m or 99999, prev.eta_min or 999)
            cur_score = (0 if v.is_open else 1, v.distance_m or 99999, v.eta_min or 999)
            if cur_score < prev_score:
                by_brand[v.brand_key] = v

        deduped = sorted(
            by_brand.values(),
            key=lambda x: (0 if x.is_open else 1, x.priority, x.distance_m or 99999),
        )
        return deduped[:limit]

    async def _fetch_retail_venues(self, lat: float, lon: float) -> list[InstantVenue]:
        url = f"{WOLT_CONSUMER_API}/v1/pages/retail?lat={lat}&lon={lon}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            data = resp.json()

        venues: list[InstantVenue] = []
        seen: set[str] = set()
        for sec in data.get("sections", []):
            for it in sec.get("items", []):
                v = it.get("venue")
                if not isinstance(v, dict):
                    continue
                slug = str(v.get("slug") or "").strip()
                if not slug or slug in seen:
                    continue
                classified = _classify_wolt_venue(v)
                if classified is None:
                    continue
                seen.add(slug)
                brand_key, _blabel, vtype, prio = classified
                loc = v.get("location")
                dist_m: int | None = None
                if isinstance(loc, list) and len(loc) == 2:
                    dist_m = int(round(haversine_m(lat, lon, float(loc[1]), float(loc[0]))))

                eta_raw = v.get("estimate_range") or v.get("estimate")
                eta_min, eta_max = parse_eta_range(str(eta_raw) if eta_raw is not None else None)
                eta_label = f"{eta_min}–{eta_max} דק׳" if (eta_min and eta_max) else (str(eta_raw) if eta_raw else None)

                rating_obj = v.get("rating") if isinstance(v.get("rating"), dict) else {}
                score = rating_obj.get("score")
                vol = rating_obj.get("volume")
                promos = [
                    sanitize_text(p.get("text"), 80)
                    for p in (v.get("promotions") or [])
                    if isinstance(p, dict) and p.get("text")
                ]
                tags = [sanitize_text(t, 32) for t in (v.get("tags") or []) if t][:5]

                # Estimate initial delivery fee before dynamic enrichment
                est_raw_fee, _, _, _, _ = compute_wolt_fees(100.0, distance_m=dist_m)
                is_wm = brand_key == "wolt_market"

                venues.append(
                    InstantVenue(
                        venue_id=f"wolt:{slug}",
                        platform="wolt",
                        platform_label="Wolt Market" if is_wm else "Wolt",
                        venue_type=vtype,  # type: ignore[arg-type]
                        slug=slug,
                        brand_key=brand_key,
                        name=sanitize_text(v.get("name"), 100),
                        address=sanitize_text(v.get("address"), 120) or None,
                        eta_min=eta_min,
                        eta_max=eta_max,
                        eta_label=eta_label,
                        is_open=bool(v.get("online", True)),
                        open_status="פתוח" if v.get("online", True) else "סגור כרגע",
                        rating=float(score) if isinstance(score, (int, float)) else None,
                        rating_volume=int(vol) if isinstance(vol, int) else None,
                        distance_m=dist_m,
                        delivery_fee_nis=est_raw_fee,
                        service_fee_note="5% (₪1.00–₪5.90)",
                        min_order_nis=70.0,
                        wolt_plus_eligible=bool(v.get("show_wolt_plus", False)) or is_wm or prio <= 15,
                        zero_markup=bool(v.get("show_zero_markup", False)),
                        promotions=promos[:3],
                        tags=tags,
                        url=f"https://wolt.com/he/isr/tel-aviv/venue/{slug}",
                        priority=prio,
                    )
                )

        venues.sort(key=lambda x: (0 if x.is_open else 1, x.priority, x.distance_m or 99999))
        return venues

    async def enrich_venue_dynamic(
        self,
        venue: InstantVenue,
        lat: float,
        lon: float,
    ) -> InstantVenue:
        """Fetch live dynamic pricing, opening hours, and ETA for a Wolt venue."""
        ckey = (venue.slug, round(lat, 3), round(lon, 3))
        now = time.monotonic()
        cached = self._dynamic_cache.get(ckey)
        if cached and (now - cached[0]) < 180.0:
            dj = cached[1]
        else:
            url = f"{WOLT_CONSUMER_API}/order-xp/web/v1/venue/slug/{venue.slug}/dynamic/?lat={lat}&lon={lon}"
            try:
                async with httpx.AsyncClient(timeout=min(self._timeout, 8.0)) as client:
                    resp = await client.get(url, headers=self._headers())
                    if resp.status_code != 200:
                        return venue
                    dj = resp.json()
                self._dynamic_cache[ckey] = (now, dj)
            except Exception:
                return venue

        dv = dj.get("venue") or {}
        dvr = dj.get("venue_raw") or {}
        specs = dvr.get("delivery_specs") or {}
        dp = specs.get("delivery_pricing") or {}

        order_min_ag = dj.get("order_minimum") or specs.get("order_minimum_no_surcharge")
        min_order = round(float(order_min_ag) / 100.0, 2) if isinstance(order_min_ag, (int, float)) and order_min_ag > 0 else venue.min_order_nis

        open_obj = dv.get("delivery_open_status") or {}
        is_open = bool(open_obj.get("is_open", dv.get("online", venue.is_open)))
        open_status = sanitize_text(open_obj.get("value"), 60) or venue.open_status

        eta_min, eta_max, eta_label = venue.eta_min, venue.eta_max, venue.eta_label
        for cfg in dv.get("delivery_configs") or []:
            if isinstance(cfg, dict) and cfg.get("method") == "homedelivery" and isinstance(cfg.get("estimate"), dict):
                est = cfg["estimate"]
                if isinstance(est.get("min"), (int, float)) and isinstance(est.get("max"), (int, float)):
                    eta_min, eta_max = int(est["min"]), int(est["max"])
                    eta_label = f"{eta_min}–{eta_max} דק׳"
                break

        raw_fee, _, _, _, _ = compute_wolt_fees(
            100.0,
            distance_m=venue.distance_m,
            pricing_spec=dp,
            min_order_nis=min_order,
        )

        # In Israel, nearly all major Wolt grocery venues participate in Wolt+ (unauthed API returns show_wolt_plus=False)
        wplus = bool(dv.get("show_wolt_plus")) or venue.wolt_plus_eligible
        return venue.model_copy(
            update={
                "eta_min": eta_min,
                "eta_max": eta_max,
                "eta_label": eta_label,
                "is_open": is_open,
                "open_status": open_status,
                "delivery_fee_nis": raw_fee,
                "min_order_nis": min_order,
                "wolt_plus_eligible": wplus,
                "pricing_spec": dp,
            }
        )

    async def search_venue_items(
        self,
        venue: InstantVenue,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[InstantProductMatch]:
        """Search a single Wolt venue's live retail assortment (with exact barcode_gtin scoring)."""
        q = (query or "").strip()
        bc = (barcode or "").strip() or None
        if not q and not bc:
            return []
        url = (
            f"{WOLT_CONSUMER_API}/consumer-api/consumer-assortment/v1/venues/slug/"
            f"{venue.slug}/assortment/items/search?language={self._lang}"
        )
        items: list[Any] = []
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                if q:
                    resp = await client.post(url, json={"q": q}, headers=self._headers())
                    if resp.status_code == 200:
                        items = resp.json().get("items") or []
                # If exact barcode requested and not already found in text search, try searching barcode directly
                if bc and not any(
                    isinstance(it, dict) and barcodes_equal(bc, str(it.get("barcode_gtin") or ""))
                    for it in items
                ):
                    resp_bc = await client.post(url, json={"q": bc}, headers=self._headers())
                    if resp_bc.status_code == 200:
                        bc_items = resp_bc.json().get("items") or []
                        if bc_items:
                            seen_ids = {str(it.get("id")) for it in items if isinstance(it, dict)}
                            for bi in bc_items:
                                if isinstance(bi, dict) and str(bi.get("id")) not in seen_ids:
                                    items.insert(0, bi)
        except Exception:
            if not items:
                return []

        return self._parse_wolt_items(venue, items, q or bc or "", barcode=bc, preferred_brand=preferred_brand, limit=limit)

    def _parse_wolt_items(
        self,
        venue: InstantVenue,
        items: list[Any],
        q: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[InstantProductMatch]:
        target_barcode = (barcode or "").strip() or None
        matches: list[InstantProductMatch] = []
        for raw in items[: max(limit * 3, 18)]:
            if not isinstance(raw, dict):
                continue
            sku = str(raw.get("id") or "").strip()
            if not sku:
                continue
            price_ag = raw.get("price")
            if not isinstance(price_ag, (int, float)) or price_ag <= 0:
                continue
            price_nis = round(float(price_ag) / 100.0, 2)
            orig_ag = raw.get("original_price")
            orig_nis = (
                round(float(orig_ag) / 100.0, 2)
                if isinstance(orig_ag, (int, float)) and orig_ag > price_ag
                else None
            )
            disc_label: str | None = None
            if orig_nis and orig_nis > price_nis:
                pct = round((1.0 - price_nis / orig_nis) * 100)
                if pct >= 3:
                    disc_label = f"-{pct}%"

            name = sanitize_text(raw.get("name"), 120)
            available = raw.get("disabled_info") is None and bool(raw.get("is_available", True))
            unit_info = sanitize_text(raw.get("unit_info"), 40) or None
            barcode = sanitize_text(raw.get("barcode_gtin"), 24) or None

            # Use native Wolt unit_price when clean, otherwise compute_unit_price
            up_nis, up_base, pack_base, ppu_label = compute_unit_price(
                price_nis,
                name=name,
                weight_text=unit_info,
                selling_method="unit",
            )
            if up_nis is None and isinstance(raw.get("unit_price"), dict):
                wup = raw["unit_price"]
                w_price = wup.get("price")
                w_base = wup.get("base")
                w_unit = str(wup.get("unit") or "").lower()
                if isinstance(w_price, (int, float)) and w_price > 0 and isinstance(w_base, (int, float)) and w_base > 0:
                    if w_unit == "gram" and w_base == 100:
                        up_nis, up_base = round(w_price / 100.0, 2), "100g"
                        ppu_label = f"₪{up_nis:.2f} / 100 גרם"
                    elif w_unit == "kilogram" and w_base == 1:
                        up_nis, up_base = round(w_price / 1000.0, 2), "100g"
                        ppu_label = f"₪{up_nis:.2f} / 100 גרם"
                    elif w_unit == "milliliter" and w_base == 100:
                        up_nis, up_base = round(w_price / 100.0, 2), "100ml"
                        ppu_label = f"₪{up_nis:.2f} / 100 מ\"ל"
                    elif w_unit == "liter" and w_base == 1:
                        up_nis, up_base = round(w_price / 1000.0, 2), "100ml"
                        ppu_label = f"₪{up_nis:.2f} / 100 מ\"ל"

            imgs = raw.get("images")
            img_url = imgs[0].get("url") if isinstance(imgs, list) and imgs and isinstance(imgs[0], dict) else None
            is_exact_bc = bool(target_barcode and barcodes_equal(target_barcode, barcode))
            score = score_product_match(q, name, preferred_brand=preferred_brand, exact_barcode=is_exact_bc)
            matches.append(
                InstantProductMatch(
                    venue_id=venue.venue_id,
                    platform="wolt",
                    sku=sku,
                    name=name,
                    price_nis=price_nis,
                    original_price_nis=orig_nis,
                    discount_label=disc_label,
                    barcode=barcode,
                    unit_info=unit_info,
                    price_per_unit=ppu_label,
                    unit_price_nis=up_nis,
                    unit_price_base=up_base,
                    pack_size_base=pack_base,
                    available=available,
                    image_url=img_url,
                    product_url=f"https://wolt.com/he/isr/tel-aviv/venue/{venue.slug}/itemid-{sku}",
                    match_score=score,
                )
            )
        return _sort_instant_matches(matches)[:limit]


class YangoDeliClient:
    """Direct live Yango Deli Israel client (service-info + v3 search)."""

    def __init__(self, timeout_seconds: float = 12.0) -> None:
        self._timeout = timeout_seconds
        self._cookies: dict[str, str] = {}
        self._csrf: str = ""
        self._session_ts: float = 0.0
        self._lock = asyncio.Lock()
        self._service_cache: dict[tuple[float, float], tuple[float, InstantVenue | None]] = {}

    async def _ensure_session(self, force: bool = False) -> tuple[dict[str, str], str]:
        now = time.monotonic()
        if not force and self._csrf and self._cookies and (now - self._session_ts) < 1200.0:
            return self._cookies, self._csrf
        async with self._lock:
            now = time.monotonic()
            if not force and self._csrf and self._cookies and (now - self._session_ts) < 1200.0:
                return self._cookies, self._csrf
            async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
                r = await client.get(
                    f"{YANGO_DELI_BASE}/he-il",
                    headers={"User-Agent": DEFAULT_UA, "Accept-Language": "he-IL,he;q=0.9"},
                )
                r.raise_for_status()
                m = re.search(r'"csrfToken"\s*:\s*"([^"]+)"', r.text)
                if not m:
                    raise RuntimeError("Could not bootstrap Yango Deli CSRF token")
                self._csrf = m.group(1)
                self._cookies = dict(client.cookies)
                self._session_ts = time.monotonic()
                return self._cookies, self._csrf

    def _api_headers(self, csrf: str) -> dict[str, str]:
        return {
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Accept-Language": "he",
            "Content-Type": "application/json",
            "Origin": YANGO_DELI_BASE,
            "Referer": f"{YANGO_DELI_BASE}/he-il",
            "x-csrf-token": csrf,
        }

    async def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(2):
            cookies, csrf = await self._ensure_session(force=(attempt == 1))
            async with httpx.AsyncClient(timeout=self._timeout, cookies=cookies) as client:
                resp = await client.post(
                    f"{YANGO_DELI_BASE}{path}",
                    headers=self._api_headers(csrf),
                    json=payload,
                )
                if resp.status_code in (401, 403) and attempt == 0:
                    continue
                resp.raise_for_status()
                return resp.json()
        return {}

    async def get_venue_status(self, lat: float, lon: float) -> InstantVenue | None:
        """Fetch live Yango Deli depot, ETA, min order, delivery fee, and open status."""
        ckey = (round(lat, 3), round(lon, 3))
        now = time.monotonic()
        cached = self._service_cache.get(ckey)
        if cached and (now - cached[0]) < 180.0:
            return cached[1]

        try:
            data = await self._post_json(
                "/api/v2/lavka/v1/api/v2/service-info",
                {"position": {"location": [lon, lat]}, "depot_type": "regular"},
            )
        except Exception:
            return None

        depot_id = str(data.get("depot_id") or "").strip()
        if not depot_id:
            self._service_cache[ckey] = (now, None)
            return None

        meta = data.get("service_metadata") or {}
        traits = meta.get("traits") or []
        eta_str = next((t.get("value") for t in traits if isinstance(t, dict) and t.get("type") == "eta"), None)
        addr = next((t.get("value") for t in traits if isinstance(t, dict) and t.get("type") == "address"), None)
        eta_min, eta_max = parse_eta_range(eta_str)
        eta_label = sanitize_text(eta_str, 30) or (f"{eta_min}–{eta_max} דק׳" if (eta_min and eta_max) else "15–30 דק׳")

        status_str = str(meta.get("status") or "open").lower()
        is_open = status_str == "open"
        open_status = "פתוח עכשיו (דארק סטור)" if is_open else "סגור כרגע"

        pc = data.get("pricing_conditions") or {}
        try:
            min_order = float(pc.get("minimal_cart_price_value") or 99.0)
        except (TypeError, ValueError):
            min_order = 99.0
        try:
            service_fee = float(pc.get("service_fee_value") or 0.0)
        except (TypeError, ValueError):
            service_fee = 0.0

        # Parse delivery fee & free delivery threshold from l10n/reward_block
        delivery_fee = 0.0
        free_threshold: float | None = min_order
        l10n = (data.get("time_slots_info") or {}).get("l10n") or data.get("l10n") or {}
        cost_txt = str(l10n.get("delivery_cost") or "")
        if "חינם" in cost_txt or "free" in cost_txt.lower():
            delivery_fee = 0.0
            free_threshold = min_order
        else:
            nums = re.findall(r"\d+(?:\.\d+)?", cost_txt)
            if nums:
                delivery_fee = float(nums[0])
                free_threshold = None

        promos: list[str] = []
        if delivery_fee == 0.0:
            promos.append(f"משלוח חינם מעל ₪{int(min_order)}")
        if service_fee == 0.0:
            promos.append("₪0 דמי תפעול")
        promos.append("תומך סיבוס (Cibus)")

        venue = InstantVenue(
            venue_id=f"yango:{depot_id}",
            platform="yango_deli",
            platform_label="Yango Deli",
            venue_type="dark_store",
            slug=depot_id,
            brand_key="yango_deli",
            name="יאנגו דלי | Yango Deli",
            address=sanitize_text(addr, 120) or None,
            eta_min=eta_min,
            eta_max=eta_max,
            eta_label=eta_label,
            is_open=is_open,
            open_status=open_status,
            delivery_fee_nis=delivery_fee,
            service_fee_note="₪0 דמי תפעול" if service_fee == 0 else f"₪{service_fee:.2f}",
            min_order_nis=min_order,
            free_delivery_threshold_nis=free_threshold,
            wolt_plus_eligible=False,
            cibus_accepted=True,
            is_surge=bool(data.get("is_surge", False)),
            promotions=promos,
            tags=["דארק סטור", "משלוח מהיר", "Cibus"],
            url=f"{YANGO_DELI_BASE}/he-il",
            priority=1,
        )
        self._service_cache[ckey] = (now, venue)
        return venue

    async def search_products(
        self,
        venue: InstantVenue,
        query: str,
        lat: float,
        lon: float,
        *,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[InstantProductMatch]:
        """Search Yango Deli live catalog for (lat, lon) with smart fallback relaxation."""
        q = (query or "").strip()
        if not q:
            return []

        matches = await self._search_once(venue, q, lat, lon, preferred_brand=preferred_brand, limit=limit)

        # If top hit is weak (< 62), retry with a simplified query (Yango search dislikes % / apostrophes / long queries)
        if not matches or matches[0].match_score < 62.0:
            alt_queries: list[str] = []
            # Clean punctuation & percentage signs
            cleaned = re.sub(r"[\'\"׳״%]+", " ", q)
            cleaned = " ".join(cleaned.split())
            if cleaned and cleaned != q:
                alt_queries.append(cleaned)
            # Singularize produce
            sing = produce_singular_query(q)
            if sing and sing != q and sing not in alt_queries:
                alt_queries.append(sing)
            # Core first 2 tokens
            toks = [t for t in cleaned.split() if len(t) >= 2 and not t.isdigit()]
            if len(toks) > 2:
                short_q = " ".join(toks[:2])
                if short_q not in alt_queries:
                    alt_queries.append(short_q)

            if alt_queries:
                extra = await self._search_once(
                    venue,
                    alt_queries[0],
                    lat,
                    lon,
                    score_against=q,
                    preferred_brand=preferred_brand,
                    limit=limit,
                )
                by_sku = {m.sku: m for m in matches}
                for m in extra:
                    prev = by_sku.get(m.sku)
                    if prev is None or m.match_score > prev.match_score:
                        by_sku[m.sku] = m
                matches = _sort_instant_matches(list(by_sku.values()))[:limit]

        return matches

    async def _search_once(
        self,
        venue: InstantVenue,
        search_text: str,
        lat: float,
        lon: float,
        *,
        score_against: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[InstantProductMatch]:
        try:
            data = await self._post_json(
                "/api/v2/lavka/v1/api/v3/search",
                {
                    "text": search_text,
                    "products_limit": max(limit * 3, 14),
                    "subcategories_limit": 0,
                    "position": {"location": [lon, lat]},
                    "depot_type": "regular",
                    "source": "manual_input",
                },
            )
        except Exception:
            return []

        target_q = score_against or search_text
        matches: list[InstantProductMatch] = []
        for p in data.get("products") or []:
            if not isinstance(p, dict):
                continue
            sku = str(p.get("id") or "").strip()
            if not sku:
                continue
            pricing = p.get("pricing") or {}
            disc = p.get("discount_pricing") or {}
            base_price_str = pricing.get("price")
            disc_price_str = disc.get("price") if isinstance(disc, dict) else None
            try:
                base_price = float(base_price_str) if base_price_str is not None else 0.0
            except (TypeError, ValueError):
                base_price = 0.0
            try:
                disc_price = float(disc_price_str) if disc_price_str is not None else 0.0
            except (TypeError, ValueError):
                disc_price = 0.0

            if disc_price > 0:
                price_nis = round(disc_price, 2)
                orig_nis = round(base_price, 2) if base_price > disc_price else None
            elif base_price > 0:
                price_nis = round(base_price, 2)
                orig_nis = None
            else:
                continue

            disc_label = sanitize_text(disc.get("discount_label"), 40) if isinstance(disc, dict) and disc.get("discount_label") else None
            if not disc_label and orig_nis and orig_nis > price_nis:
                pct = round((1.0 - price_nis / orig_nis) * 100)
                if pct >= 3:
                    disc_label = f"-{pct}%"

            name = sanitize_text(p.get("title") or p.get("long_title"), 120)
            amount = sanitize_text(p.get("amount"), 40) or None
            available = bool(p.get("available", True))
            deep_link = str(p.get("deep_link") or "").strip()
            prod_url = f"{YANGO_DELI_BASE}/he-il/good/{deep_link}" if deep_link else f"{YANGO_DELI_BASE}/he-il/search?text={search_text}"

            img_obj = p.get("snippet_image") or {}
            img_tpl = img_obj.get("url") if isinstance(img_obj, dict) else None
            img_url = str(img_tpl).replace("{w}", "300").replace("{h}", "300") if img_tpl else None

            up_nis, up_base, pack_base, ppu_label = compute_unit_price(
                price_nis,
                name=name,
                weight_text=amount,
                selling_method="unit",
            )
            score = score_product_match(target_q, name, preferred_brand=preferred_brand)
            matches.append(
                InstantProductMatch(
                    venue_id=venue.venue_id,
                    platform="yango_deli",
                    sku=sku,
                    name=name,
                    price_nis=price_nis,
                    original_price_nis=orig_nis,
                    discount_label=disc_label,
                    unit_info=amount,
                    price_per_unit=ppu_label,
                    unit_price_nis=up_nis,
                    unit_price_base=up_base,
                    pack_size_base=pack_base,
                    available=available,
                    image_url=img_url,
                    product_url=prod_url,
                    match_score=score,
                )
            )
        return _sort_instant_matches(matches)[:limit]


class GoodPharmInstantClient:
    """Direct public WooCommerce Store API client for Good Pharm Israel."""

    def __init__(self, timeout_seconds: float = 10.0) -> None:
        self._timeout = timeout_seconds

    def venue_info(self) -> InstantVenue:
        return InstantVenue(
            venue_id="direct:good_pharm",
            platform="direct_express",
            platform_label="Direct Express",
            venue_type="pharma",
            slug="good_pharm",
            brand_key="good_pharm",
            name="גוד פארם | Good Pharm (ישיר)",
            eta_min=60,
            eta_max=180,
            eta_label="משלוח מהיר (מהיום להיום)",
            is_open=True,
            open_status="אונליין",
            delivery_fee_nis=19.90,
            service_fee_note="₪0 דמי תפעול",
            min_order_nis=None,
            free_delivery_threshold_nis=199.0,
            promotions=["משלוח חינם מעל ₪199"],
            tags=["פארם", "חטיפים ושתייה", "ניקיון ותינוקות"],
            url="https://goodpharm.co.il/",
            priority=28,
        )

    async def search_products(
        self,
        venue: InstantVenue,
        query: str,
        *,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[InstantProductMatch]:
        q = (query or "").strip()
        if not q:
            return []
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(
                    GOOD_PHARM_STORE_API,
                    params={"search": q, "per_page": max(limit * 2, 10)},
                    headers={"User-Agent": DEFAULT_UA, "Accept": "application/json"},
                )
                if resp.status_code != 200:
                    return []
                rows = resp.json()
        except Exception:
            return []

        matches: list[InstantProductMatch] = []
        for raw in rows if isinstance(rows, list) else []:
            if not isinstance(raw, dict):
                continue
            sku = str(raw.get("id") or "").strip()
            prices = raw.get("prices") or {}
            minor = int(prices.get("currency_minor_unit") or 2)
            div = 10 ** minor
            try:
                price_nis = round(float(prices.get("price") or 0) / div, 2)
                reg_nis = round(float(prices.get("regular_price") or 0) / div, 2)
            except (TypeError, ValueError):
                continue
            if price_nis <= 0:
                continue
            orig_nis = reg_nis if reg_nis > price_nis else None
            name = sanitize_text(html.unescape(str(raw.get("name") or "")), 120)
            up_nis, up_base, pack_base, ppu_label = compute_unit_price(price_nis, name=name)
            imgs = raw.get("images") or []
            img_url = imgs[0].get("src") if isinstance(imgs, list) and imgs and isinstance(imgs[0], dict) else None
            score = score_product_match(q, name, preferred_brand=preferred_brand)
            matches.append(
                InstantProductMatch(
                    venue_id=venue.venue_id,
                    platform="direct_express",
                    sku=sku,
                    name=name,
                    price_nis=price_nis,
                    original_price_nis=orig_nis,
                    price_per_unit=ppu_label,
                    unit_price_nis=up_nis,
                    unit_price_base=up_base,
                    pack_size_base=pack_base,
                    available=bool(raw.get("is_in_stock", True)),
                    image_url=img_url,
                    product_url=raw.get("permalink"),
                    match_score=score,
                )
            )
        return _sort_instant_matches(matches)[:limit]


def _sort_instant_matches(matches: list[InstantProductMatch]) -> list[InstantProductMatch]:
    """Rank instant product matches: in-stock strong matches first, then lowest unit/item price."""
    def _tier(m: InstantProductMatch) -> int:
        if not m.available:
            return 3
        if m.match_score >= 70.0:
            return 0
        if m.match_score >= 50.0:
            return 1
        return 2

    return sorted(
        matches,
        key=lambda m: (
            _tier(m),
            -round(m.match_score / 10.0),
            m.unit_price_nis if m.unit_price_nis is not None else m.price_nis,
            m.price_nis,
        ),
    )


# Direct Express platforms backed by groceries_mcp providers
DIRECT_EXPRESS_DEFS: dict[str, dict[str, Any]] = {
    "tiv_taam": {
        "venue_id": "direct:tiv_taam",
        "brand_key": "tiv_taam",
        "venue_type": "supermarket",
        "name": "טיב טעם בקליק | אקספרס ישיר",
        "eta_min": 90,
        "eta_max": 150,
        "eta_label": "אקספרס ~2 שעות",
        "delivery_fee_nis": 29.90,
        "min_order_nis": 300.0,
        "free_delivery_threshold_nis": None,
        "url": "https://www.tivtaam.co.il/",
        "promotions": ["מחירי אתר ישירים (ללא עמלת וולט)", "פתוח בשבת"],
        "tags": ["אקספרס 2 שעות", "ישיר מהרשת", "פתוח בשבת"],
    },
    "super_yuda": {
        "venue_id": "direct:super_yuda",
        "brand_key": "super_yuda",
        "venue_type": "supermarket",
        "name": "סופר יודה | משלוח ישיר",
        "eta_min": 60,
        "eta_max": 120,
        "eta_label": "אקספרס 1–2 שעות",
        "delivery_fee_nis": 29.90,
        "min_order_nis": 150.0,
        "free_delivery_threshold_nis": None,
        "url": "https://www.superyuda.co.il/",
        "promotions": ["מחירי רשת ישירים (ללא עמלת וולט)"],
        "tags": ["משלוח מהיר", "ישיר מהרשת"],
    },
    "noy_hasade": {
        "venue_id": "direct:noy_hasade",
        "brand_key": "noy_hasade",
        "venue_type": "produce",
        "name": "נוי השדה | משלוח ישיר מהיום להיום",
        "eta_min": 90,
        "eta_max": 180,
        "eta_label": "מהיום להיום (2–3 שעות)",
        "delivery_fee_nis": 28.00,
        "min_order_nis": 180.0,
        "free_delivery_threshold_nis": None,
        "url": "https://noyhasade.co.il/",
        "promotions": ["ירקות ופירות טריים ישירות מהחקלאי"],
        "tags": ["ירקות ופירות", "מהיום להיום"],
    },
}


# ---------------------------------------------------------------------------
# Instant Comparison Engine
# ---------------------------------------------------------------------------


class InstantComparisonEngine:
    """Orchestrates parallel live comparison across Wolt venues, Yango Deli, and Direct Express."""

    def __init__(
        self,
        *,
        config: GroceriesConfig,
        registry: Any,
        memory: GroceryMemory,
        discounts: DiscountCache | None = None,
        tracer: TraceLogger | None = None,
    ) -> None:
        self._cfg = config
        self._registry = registry
        self._memory = memory
        self._discounts = discounts
        self._tracer = tracer
        self.wolt = WoltInstantClient(timeout_seconds=config.http_timeout_seconds, lang=config.default_lang)
        self.yango = YangoDeliClient(timeout_seconds=config.http_timeout_seconds)
        self.good_pharm = GoodPharmInstantClient(timeout_seconds=min(config.http_timeout_seconds, 10.0))

    def _build_direct_venues(self, include_good_pharm: bool = False) -> list[InstantVenue]:
        out: list[InstantVenue] = []
        for cid, meta in DIRECT_EXPRESS_DEFS.items():
            try:
                self._registry.get(cid)
            except KeyError:
                continue
            out.append(
                InstantVenue(
                    venue_id=meta["venue_id"],
                    platform="direct_express",
                    platform_label="Direct Express",
                    venue_type=meta["venue_type"],
                    slug=cid,
                    brand_key=meta["brand_key"],
                    name=meta["name"],
                    eta_min=meta["eta_min"],
                    eta_max=meta["eta_max"],
                    eta_label=meta["eta_label"],
                    is_open=True,
                    open_status="זמין להזמנה",
                    delivery_fee_nis=meta["delivery_fee_nis"],
                    service_fee_note="₪0 דמי תפעול",
                    min_order_nis=meta["min_order_nis"],
                    free_delivery_threshold_nis=meta["free_delivery_threshold_nis"],
                    promotions=list(meta["promotions"]),
                    tags=list(meta["tags"]),
                    url=meta["url"],
                    direct_chain_id=cid,
                    priority=22,
                )
            )
        if include_good_pharm:
            out.append(self.good_pharm.venue_info())
        return out

    async def list_venues(
        self,
        *,
        city: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
        limit_wolt: int = 24,
    ) -> dict[str, Any]:
        """Discover all live instant grocery platforms & venues for a location."""
        r_lat, r_lon, city_label = resolve_city_coords(city, lat, lon)
        wolt_task = self.wolt.discover_venues(r_lat, r_lon, dedupe_brands=True, limit=limit_wolt)
        yango_task = self.yango.get_venue_status(r_lat, r_lon)
        wolt_res, yango_res = await asyncio.gather(wolt_task, yango_task, return_exceptions=True)

        wolt_venues = wolt_res if isinstance(wolt_res, list) else []
        yango_venue = yango_res if isinstance(yango_res, InstantVenue) else None
        direct_venues = self._build_direct_venues(include_good_pharm=True)

        return {
            "city": city_label,
            "lat": r_lat,
            "lon": r_lon,
            "cities": [
                {"name": heb, "en": eng, "lat": clat, "lon": clon}
                for k, (clat, clon, heb, eng) in ISRAELI_CITIES.items()
                if k.isascii() and "-" not in k and "'" not in k
            ],
            "wolt_venues": [v.model_dump(exclude={"pricing_spec"}) for v in wolt_venues],
            "yango_deli": yango_venue.model_dump(exclude={"pricing_spec"}) if yango_venue else None,
            "direct_express": [v.model_dump(exclude={"pricing_spec"}) for v in direct_venues],
        }

    async def search_single(
        self,
        query: str,
        *,
        city: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
        max_wolt_venues: int = 6,
        preferred_brand: str | None = None,
        limit_per_venue: int = 4,
    ) -> dict[str, Any]:
        """Fast single-product search across top Wolt venues + Yango Deli + Direct Express."""
        r_lat, r_lon, city_label = resolve_city_coords(city, lat, lon)
        wolt_all, yango_venue = await asyncio.gather(
            self.wolt.discover_venues(r_lat, r_lon, dedupe_brands=True, limit=max(max_wolt_venues, 10)),
            self.yango.get_venue_status(r_lat, r_lon),
        )
        wolt_pick = [v for v in wolt_all if v.is_open][:max_wolt_venues] or wolt_all[:max_wolt_venues]
        venues: list[InstantVenue] = [*wolt_pick]
        if yango_venue:
            venues.append(yango_venue)
        venues.extend(self._build_direct_venues(include_good_pharm=False))

        async def _search_v(v: InstantVenue) -> tuple[InstantVenue, list[InstantProductMatch]]:
            hits = await self._search_venue(v, query, r_lat, r_lon, preferred_brand=preferred_brand, limit=limit_per_venue)
            return v, hits

        results = await asyncio.gather(*(_search_v(v) for v in venues))
        out_venues: list[dict[str, Any]] = []
        flat: list[dict[str, Any]] = []
        for v, hits in results:
            if not hits:
                continue
            out_venues.append(v.model_dump(exclude={"pricing_spec"}))
            for m in hits:
                if m.match_score >= 45.0:
                    flat.append(
                        {
                            **m.model_dump(exclude_none=True),
                            "venue_name": v.name,
                            "platform_label": v.platform_label,
                            "eta_label": v.eta_label,
                            "eta_min": v.eta_min,
                            "delivery_fee_nis": v.delivery_fee_nis,
                            "is_open": v.is_open,
                        }
                    )

        flat.sort(key=lambda x: (0 if x.get("available", True) else 1, x.get("price_nis", 9999)))
        return {
            "query": query,
            "city": city_label,
            "lat": r_lat,
            "lon": r_lon,
            "venues": out_venues,
            "matches": flat,
        }

    async def search_single_venue(
        self,
        venue_id: str,
        query: str,
        *,
        city: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
        limit: int = 8,
    ) -> dict[str, Any]:
        """Search a single specific instant venue (Wolt slug, Yango depot, or Direct Express chain) for manual replacement picking."""
        r_lat, r_lon, city_label = resolve_city_coords(city, lat, lon)
        vid = (venue_id or "").strip()
        q = (query or "").strip()
        if not vid or not q:
            return {"venue_id": vid, "query": q, "items": []}

        venue: InstantVenue | None = None
        if vid.startswith("wolt:"):
            slug = vid.split(":", 1)[1]
            venue = InstantVenue(
                venue_id=vid,
                platform="wolt",
                platform_label="Wolt",
                venue_type="supermarket",
                slug=slug,
                brand_key=slug,
                name=slug,
                url=f"https://wolt.com/he/isr/tel-aviv/venue/{slug}",
            )
        elif vid.startswith("yango:"):
            venue = await self.yango.get_venue_status(r_lat, r_lon)
        elif vid.startswith("direct:"):
            cid = vid.split(":", 1)[1]
            for dv in self._build_direct_venues(include_good_pharm=True):
                if dv.venue_id == vid or dv.slug == cid:
                    venue = dv
                    break

        if venue is None:
            return {"venue_id": vid, "query": q, "items": []}

        hits = await self._search_venue(venue, q, r_lat, r_lon, limit=limit)
        avail = [h for h in hits if h.available] or hits
        return {
            "venue_id": vid,
            "query": q,
            "city": city_label,
            "items": [h.model_dump(exclude_none=True) for h in avail[:limit]],
        }

    async def _search_venue(
        self,
        venue: InstantVenue,
        query: str,
        lat: float,
        lon: float,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[InstantProductMatch]:
        if venue.platform == "wolt":
            return await self.wolt.search_venue_items(
                venue, query, barcode=barcode, preferred_brand=preferred_brand, limit=limit
            )
        if venue.platform == "yango_deli":
            return await self.yango.search_products(venue, query, lat, lon, preferred_brand=preferred_brand, limit=limit)
        if venue.slug == "good_pharm":
            return await self.good_pharm.search_products(venue, query, preferred_brand=preferred_brand, limit=limit)
        if venue.direct_chain_id:
            try:
                provider = self._registry.get(venue.direct_chain_id)
                pm_list = await provider.search_products(
                    query, barcode=barcode, preferred_brand=preferred_brand, limit=limit
                )
            except Exception:
                return []
            return [
                InstantProductMatch(
                    venue_id=venue.venue_id,
                    platform="direct_express",
                    sku=pm.sku,
                    name=pm.name,
                    price_nis=pm.price_nis,
                    barcode=pm.barcode,
                    price_per_unit=pm.price_per_unit,
                    unit_price_nis=pm.unit_price_nis,
                    unit_price_base=pm.unit_price_base,
                    pack_size_base=pm.pack_size_base,
                    available=pm.available,
                    product_url=pm.product_url,
                    match_score=pm.match_score,
                )
                for pm in pm_list
            ]
        return []

    async def compare_basket(
        self,
        raw_items: list[str | dict[str, Any]],
        *,
        city: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
        wolt_plus: bool = False,
        include_wolt_market: bool = True,
        include_wolt_chains: bool = True,
        include_yango_deli: bool = True,
        include_direct_express: bool = True,
        include_good_pharm: bool = False,
        include_scheduled_benchmark: bool = True,
        selected_wolt_slugs: list[str] | None = None,
        max_wolt_venues: int = 6,
        sort_by: Literal["value", "fastest", "coverage", "subtotal"] = "value",
        apply_discounts: bool = True,
        allow_private_label: bool = True,
        check_dietary: bool = True,
    ) -> InstantComparisonResult:
        """Run a full parallel instant grocery basket comparison across Wolt, Yango Deli & Direct Express."""
        overall_timer = SpanTimer()
        r_lat, r_lon, city_label = resolve_city_coords(city, lat, lon)
        rules = self._memory.get_rules()
        veg_enabled = bool((rules.get("vegetarian_member") or {}).get("enabled", False)) and check_dietary

        # Step 1: Parse & deduplicate shopping list lines
        parsed_entries: list[tuple[str, Any, str | None, str | None, str | None, bool | None]] = []
        seen_keys: dict[tuple[str, str, str], int] = {}
        for raw_entry in raw_items:
            explicit_brand: str | None = None
            explicit_bc: str | None = None
            generic_query: str | None = None
            lock_brand_flag: bool | None = None
            if isinstance(raw_entry, dict):
                raw_text = str(raw_entry.get("query") or raw_entry.get("name") or "").strip()
                generic_query = str(raw_entry.get("generic_query") or raw_entry.get("generic_name") or "").strip() or None
                if "lock_brand" in raw_entry and raw_entry["lock_brand"] is not None:
                    lock_brand_flag = bool(raw_entry["lock_brand"])
                raw_bc = str(raw_entry.get("barcode") or raw_entry.get("gtin") or "").strip()
                if raw_bc and raw_bc.isdigit() and len(raw_bc) >= 8:
                    explicit_bc = raw_bc
                explicit_brand = str(raw_entry.get("brand") or raw_entry.get("preferred_brand") or "").strip() or None
                if not raw_text:
                    continue
                parsed = parse_grocery_line(raw_text)
                if raw_entry.get("quantity") is not None:
                    try:
                        qv = float(raw_entry["quantity"])
                        if qv > 0:
                            parsed.quantity = qv
                    except (TypeError, ValueError):
                        pass
                if raw_entry.get("unit"):
                    u_val = str(raw_entry["unit"]).strip().lower()
                    if u_val in ("unit", "kg", "g", "l", "ml"):
                        parsed.unit = u_val
            else:
                raw_text = str(raw_entry or "").strip()
                if not raw_text:
                    continue
                parsed = parse_grocery_line(raw_text)

            if not parsed.query:
                continue
            nk = (" ".join(parsed.query.lower().split()), parsed.unit, explicit_bc or "")
            if nk in seen_keys:
                idx = seen_keys[nk]
                prev_raw, prev_p, prev_b, prev_bc, prev_gen, prev_lock = parsed_entries[idx]
                prev_p.quantity = round(prev_p.quantity + parsed.quantity, 3)
                parsed_entries[idx] = (
                    prev_raw,
                    prev_p,
                    prev_b or explicit_brand,
                    prev_bc or explicit_bc,
                    prev_gen or generic_query,
                    prev_lock if prev_lock is not None else lock_brand_flag,
                )
            else:
                seen_keys[nk] = len(parsed_entries)
                parsed_entries.append((raw_text, parsed, explicit_brand, explicit_bc, generic_query, lock_brand_flag))

        if not parsed_entries:
            return InstantComparisonResult(
                city=city_label,
                lat=r_lat,
                lon=r_lon,
                wolt_plus=wolt_plus,
                total_items=0,
                notes=["Empty shopping list."],
                duration_ms=round(overall_timer.elapsed_ms, 1),
            )

        # Step 2: Discover live venues + fetch cached club discounts in parallel
        async def _discover_wolt() -> list[InstantVenue]:
            if not (include_wolt_market or include_wolt_chains or selected_wolt_slugs):
                return []
            try:
                return await self.wolt.discover_venues(r_lat, r_lon, dedupe_brands=not bool(selected_wolt_slugs), limit=40)
            except Exception:
                return []

        async def _discover_yango() -> InstantVenue | None:
            if not include_yango_deli:
                return None
            try:
                return await self.yango.get_venue_status(r_lat, r_lon)
            except Exception:
                return None

        async def _fetch_discounts() -> dict[str, Any]:
            if not apply_discounts or self._discounts is None or not self._discounts.enabled:
                return {}
            try:
                return await self._discounts.get_snapshot()
            except Exception:
                return {}

        wolt_discovered, yango_venue, discount_snapshot = await asyncio.gather(
            _discover_wolt(),
            _discover_yango(),
            _fetch_discounts(),
        )

        # Select Wolt venues to compare
        selected_wolt: list[InstantVenue] = []
        if selected_wolt_slugs:
            want = {s.strip().lower() for s in selected_wolt_slugs if s.strip()}
            selected_wolt = [v for v in wolt_discovered if v.slug.lower() in want]
        else:
            candidates = []
            for v in wolt_discovered:
                if v.brand_key == "wolt_market" and not include_wolt_market:
                    continue
                if v.brand_key != "wolt_market" and not include_wolt_chains:
                    continue
                # By default prefer general grocery/supermarkets/convenience over pure produce/pharma
                if v.venue_type in ("dark_store", "supermarket", "convenience"):
                    candidates.append(v)
            # Keep open venues first, up to max_wolt_venues
            open_c = [v for v in candidates if v.is_open]
            closed_c = [v for v in candidates if not v.is_open]
            selected_wolt = (open_c + closed_c)[: max(1, min(max_wolt_venues, 12))]

        # Enrich selected Wolt venues with live dynamic pricing & exact ETA in parallel!
        if selected_wolt:
            selected_wolt = list(
                await asyncio.gather(*(self.wolt.enrich_venue_dynamic(v, r_lat, r_lon) for v in selected_wolt))
            )

        active_venues: list[InstantVenue] = [*selected_wolt]
        if yango_venue is not None:
            active_venues.append(yango_venue)
        if include_direct_express:
            active_venues.extend(self._build_direct_venues(include_good_pharm=include_good_pharm))

        if not active_venues:
            return InstantComparisonResult(
                city=city_label,
                lat=r_lat,
                lon=r_lon,
                wolt_plus=wolt_plus,
                total_items=len(parsed_entries),
                available_wolt_venues_count=len(wolt_discovered),
                notes=["No active instant delivery venues matched the selected filters."],
                duration_ms=round(overall_timer.elapsed_ms, 1),
            )

        # Step 3: Search all items across all active venues in parallel (per-venue concurrency cap)
        venue_sems: dict[str, asyncio.Semaphore] = {v.venue_id: asyncio.Semaphore(5) for v in active_venues}

        async def _resolve_item(
            raw_line: str,
            parsed: Any,
            explicit_brand: str | None,
            explicit_bc: str | None = None,
            generic_query: str | None = None,
            lock_brand_flag: bool | None = None,
        ) -> InstantResolvedItem:
            dietary_warn = check_dietary_warning(parsed.query, vegetarian_household_member=veg_enabled)
            mem = self._memory.lookup_item(parsed.query)
            q_brand = detect_specified_brand(parsed.query)
            mem_brand = (
                (mem.get("preferred_brand") if mem and mem.get("preferred_brand") else None)
                or (self._memory.lookup_preferred_brand(parsed.query) if not q_brand else None)
            )
            specified_brand = explicit_brand or q_brand or mem_brand
            priv_owner = is_store_private_label_barcode(explicit_bc)
            usable_bc = explicit_bc if (explicit_bc and not priv_owner) else None

            catalog_allow_cheaper = bool(
                (lock_brand_flag is False or (allow_private_label and lock_brand_flag is not True))
                and (generic_query or parsed.query)
            )
            if catalog_allow_cheaper:
                search_q = generic_query or parsed.query
                brand_specified = False
                specified_brand = None
            elif lock_brand_flag is True:
                search_q = parsed.query
                brand_specified = True
            else:
                search_q = parsed.query
                brand_specified = bool(specified_brand) or (not allow_private_label)
            min_accept = 62.0 if brand_specified else 50.0

            # Build progressively simpler core queries for finding in-stock similar replacements
            sub_queries = build_substitute_queries(
                parsed.query,
                generic_query=generic_query,
                specified_brand=specified_brand,
            )

            async def _run_venue(
                v: InstantVenue,
            ) -> tuple[str, InstantProductMatch | None, list[InstantProductMatch]]:
                sub_by_sku: dict[str, InstantProductMatch] = {}
                async with venue_sems[v.venue_id]:
                    hits = await self._search_venue(
                        v,
                        search_q,
                        r_lat,
                        r_lon,
                        barcode=usable_bc if brand_specified else None,
                        preferred_brand=specified_brand if brand_specified else None,
                        limit=5,
                    )
                    # Wolt/Yango titles often put pack size in unit_info instead of title; if full query missed,
                    # retry once with pack-size suffix stripped (e.g. "קוטג' 5% 250 גרם" -> "קוטג' 5%").
                    if not hits or hits[0].match_score < min_accept:
                        short_q = re.sub(
                            r"\s*\b\d+(?:\.\d+)?\s*(?:גרם|גר'?|ג'?|ק\"ג|ק״ג|קג|ליטר|ל'?|מ\"ל|מ״ל|מל|יח'?|יחידות)\b",
                            "",
                            search_q,
                        ).strip()
                        if short_q and short_q != search_q and len(short_q) >= 2:
                            short_hits = await self._search_venue(
                                v,
                                short_q,
                                r_lat,
                                r_lon,
                                barcode=usable_bc if brand_specified else None,
                                preferred_brand=specified_brand if brand_specified else None,
                                limit=5,
                            )
                            if short_hits and (not hits or short_hits[0].match_score > hits[0].match_score):
                                hits = short_hits
                    # If brand-agnostic search still missed on this venue and we have a reference barcode, rescue!
                    if (not hits or hits[0].match_score < min_accept) and usable_bc and not brand_specified:
                        bc_hits = await self._search_venue(
                            v,
                            parsed.query,
                            r_lat,
                            r_lon,
                            barcode=usable_bc,
                            preferred_brand=None,
                            limit=3,
                        )
                        if bc_hits:
                            hits = bc_hits

                    best = next((h for h in hits if h.available and h.match_score >= min_accept), None) if hits else None
                    if best is None and hits and hits[0].match_score >= min_accept:
                        best = hits[0]

                    # Smart similar-item suggestions when exact item is out-of-stock / not carried:
                    # 1) Keep any available near-misses from already-fetched hits
                    # 2) Run up to 1-2 clean core-term queries (e.g. "ביצים", "חלב 3%", "לחם", "גבינה צהובה")
                    #    so stores that carry a different brand/pack size surface up to 3 real replacements!
                    if best is None:
                        for h in hits or []:
                            if h.available and h.match_score >= 48.0:
                                prev = sub_by_sku.get(h.sku)
                                if prev is None or h.match_score > prev.match_score:
                                    sub_by_sku[h.sku] = h

                        for sq in sub_queries:
                            if len(sub_by_sku) >= 3:
                                break
                            if sq.lower() == search_q.lower():
                                continue
                            sub_hits = await self._search_venue(
                                v,
                                sq,
                                r_lat,
                                r_lon,
                                barcode=None,
                                preferred_brand=None,
                                limit=5,
                            )
                            for h in sub_hits:
                                if h.available and h.match_score >= 50.0:
                                    prev = sub_by_sku.get(h.sku)
                                    if prev is None or h.match_score > prev.match_score:
                                        sub_by_sku[h.sku] = h
                            if sub_by_sku:
                                break

                sub_opts = _sort_instant_matches(list(sub_by_sku.values()))[:3]
                return v.venue_id, best, sub_opts

            v_results = await asyncio.gather(*(_run_venue(v) for v in active_venues))
            matches: dict[str, InstantProductMatch] = {}
            substitutes: dict[str, InstantProductMatch] = {}
            substitute_options: dict[str, list[InstantProductMatch]] = {}
            missing: list[str] = []
            for vid, m, sub_opts in v_results:
                if m is not None:
                    matches[vid] = m
                    if not dietary_warn and veg_enabled:
                        dw = check_dietary_warning(m.name, vegetarian_household_member=veg_enabled)
                        if dw:
                            dietary_warn = dw
                else:
                    missing.append(vid)
                    if sub_opts:
                        substitutes[vid] = sub_opts[0]
                        substitute_options[vid] = sub_opts

            cheapest_vid: str | None = None
            if matches:
                cheapest_vid = min(
                    matches.items(),
                    key=lambda kv: kv[1].unit_price_nis if kv[1].unit_price_nis is not None else kv[1].price_nis,
                )[0]

            return InstantResolvedItem(
                raw=raw_line,
                query=parsed.query,
                quantity=parsed.quantity,
                unit=parsed.unit,
                brand_specified=brand_specified,
                dietary_warning=dietary_warn,
                cheapest_venue_id=cheapest_vid,
                matches=matches,
                substitutes=substitutes,
                substitute_options=substitute_options,
                missing_venues=missing,
            )

        # Optional scheduled benchmark task (runs concurrently with instant searches!)
        async def _run_scheduled_benchmark() -> dict[str, Any] | None:
            if not include_scheduled_benchmark:
                return None
            try:
                bench_res = await self._registry.resolve_basket(
                    raw_items,
                    memory=self._memory,
                    chains=[ChainId.RAMI_LEVY.value, ChainId.SHUFERSAL.value],
                    channel="online",
                    apply_discounts=apply_discounts,
                    use_memory=True,
                    check_dietary=False,
                    allow_private_label=allow_private_label,
                )
                valid = [s for s in bench_res.chain_summaries if s.matched_count > 0]
                if not valid:
                    return None
                top = valid[0]
                net = top.net_effective_total_nis or top.imputed_total_with_delivery_nis or top.estimated_subtotal_nis
                return {
                    "chain": top.chain.value,
                    "display_name": top.display_name,
                    "matched_count": top.matched_count,
                    "total_items": bench_res.total_items,
                    "items_subtotal_nis": top.estimated_subtotal_nis,
                    "delivery_fee_nis": top.delivery_fee_nis,
                    "club_discount_nis": top.best_club_discount_nis or 0.0,
                    "net_effective_total_nis": round(float(net), 2),
                    "eta_label": "מתוזמן (מהיום למחר)",
                }
            except Exception:
                return None

        resolved_items_task = asyncio.gather(
            *(
                _resolve_item(r_line, p_obj, b_str, bc_str, gen_str, lock_b)
                for r_line, p_obj, b_str, bc_str, gen_str, lock_b in parsed_entries
            )
        )
        resolved_items_raw, scheduled_benchmark = await asyncio.gather(
            resolved_items_task,
            _run_scheduled_benchmark(),
        )
        resolved_items = list(resolved_items_raw)

        # Step 4: Unit-price normalization & median imputation across venues
        from statistics import median

        item_refs: list[tuple[str | None, float | None, float]] = []
        for item in resolved_items:
            bases = [m.unit_price_base for m in item.matches.values() if m.unit_price_base and m.unit_price_nis is not None]
            if bases:
                dom_base = max(set(bases), key=bases.count)
                sizes = [
                    m.pack_size_base
                    for m in item.matches.values()
                    if m.unit_price_base == dom_base and m.pack_size_base and m.pack_size_base > 0
                ]
                ref_size = float(median(sizes)) if sizes else None
            else:
                dom_base, ref_size = None, None

            norm_costs: list[float] = []
            for m in item.matches.values():
                if dom_base and ref_size and m.unit_price_base == dom_base and m.unit_price_nis is not None:
                    if dom_base in ("100g", "100ml"):
                        norm_costs.append((m.unit_price_nis / 100.0) * ref_size * item.quantity)
                    else:
                        norm_costs.append(m.unit_price_nis * ref_size * item.quantity)
                elif m.price_nis > 0:
                    norm_costs.append(m.price_nis * item.quantity)
            med_cost = float(median(norm_costs)) if norm_costs else 0.0
            item.median_cost_nis = round(med_cost, 2)
            item_refs.append((dom_base, ref_size, med_cost))

        # Step 5: Build per-venue summaries with exact delivery, service, Wolt+, small-order & club math
        summaries: list[InstantVenueSummary] = []
        total_items = len(resolved_items)

        for v in active_venues:
            matched_cnt = 0
            substitute_cnt = 0
            missing_names: list[str] = []
            subtotal = 0.0
            norm_total = 0.0
            imputed_total = 0.0
            promo_savings = 0.0

            for item, (dom_base, ref_size, med_cost) in zip(resolved_items, item_refs):
                m = item.matches.get(v.venue_id)
                if m is not None:
                    matched_cnt += 1
                    raw_line = m.price_nis * item.quantity
                    subtotal += raw_line
                    if m.original_price_nis and m.original_price_nis > m.price_nis:
                        promo_savings += (m.original_price_nis - m.price_nis) * item.quantity
                    if (
                        dom_base
                        and ref_size
                        and m.unit_price_base == dom_base
                        and m.unit_price_nis is not None
                        and (not m.pack_size_base or (ref_size / m.pack_size_base) <= 4.0)
                    ):
                        if dom_base in ("100g", "100ml"):
                            line_norm = (m.unit_price_nis / 100.0) * ref_size * item.quantity
                        else:
                            line_norm = m.unit_price_nis * ref_size * item.quantity
                        cap = max(med_cost * 3.0, raw_line * 3.0) if med_cost > 0 else raw_line * 3.0
                        if cap > 0 and line_norm > cap:
                            line_norm = raw_line
                    else:
                        line_norm = raw_line
                    norm_total += line_norm
                    imputed_total += line_norm
                else:
                    missing_names.append(item.query or item.raw)
                    if v.venue_id in item.substitutes:
                        substitute_cnt += 1
                    imputed_total += med_cost

            subtotal_r = round(subtotal, 2)
            norm_r = round(norm_total, 2) if matched_cnt > 0 else None
            imputed_r = round(imputed_total, 2) if matched_cnt > 0 else None
            promo_r = round(promo_savings, 2)
            cov_pct = round((matched_cnt / total_items) * 100.0, 1) if total_items else 0.0

            # Compute exact platform fees & checkout eligibility
            raw_deliv = 0.0
            eff_deliv = 0.0
            wplus_saved = 0.0
            service_fee = 0.0
            small_order_fee = 0.0
            meets_min: bool | None = None
            can_checkout = matched_cnt > 0
            min_order_gap = 0.0

            if matched_cnt > 0:
                if v.platform == "wolt":
                    min_ord = v.min_order_nis or 70.0
                    raw_deliv, eff_deliv, wplus_saved, service_fee, small_order_fee = compute_wolt_fees(
                        subtotal_r,
                        distance_m=v.distance_m,
                        pricing_spec=v.pricing_spec,
                        min_order_nis=min_ord,
                        wolt_plus=wolt_plus,
                        wolt_plus_eligible=v.wolt_plus_eligible,
                    )
                    meets_min = subtotal_r >= min_ord
                    # Wolt allows checkout below minimum via small_order_fee
                    can_checkout = True
                    min_order_gap = round(max(0.0, min_ord - subtotal_r), 2)
                elif v.platform == "yango_deli":
                    raw_deliv = float(v.delivery_fee_nis or 0.0)
                    if v.free_delivery_threshold_nis is not None and subtotal_r >= v.free_delivery_threshold_nis:
                        eff_deliv = 0.0
                    else:
                        eff_deliv = raw_deliv
                    service_fee = 0.0
                    if v.min_order_nis is not None:
                        meets_min = subtotal_r >= v.min_order_nis
                        can_checkout = bool(meets_min)
                        min_order_gap = round(max(0.0, v.min_order_nis - subtotal_r), 2)
                else:
                    # Direct Express (hard minimum order blocks checkout)
                    raw_deliv = float(v.delivery_fee_nis or 0.0)
                    if v.free_delivery_threshold_nis is not None and subtotal_r >= v.free_delivery_threshold_nis:
                        eff_deliv = 0.0
                    else:
                        eff_deliv = raw_deliv
                    service_fee = 0.0
                    if v.min_order_nis is not None:
                        meets_min = subtotal_r >= v.min_order_nis
                        can_checkout = bool(meets_min)
                        min_order_gap = round(max(0.0, v.min_order_nis - subtotal_r), 2)

            # Apply cached fid-mcp club discounts (Wolt vouchers apply to all Wolt venues; chain vouchers to direct)
            club_name: str | None = None
            club_disc_nis = 0.0
            club_disc_pct: float | None = None
            club_title: str | None = None
            if discount_snapshot and self._discounts is not None and matched_cnt > 0:
                fid_key = "wolt_market" if v.platform == "wolt" else (v.direct_chain_id or v.brand_key)
                q_disc = self._discounts.best_quote_from_snapshot(
                    discount_snapshot,
                    fid_key,
                    purchase_amount_nis=subtotal_r + eff_deliv + service_fee,
                    channel="online",
                )
                if q_disc is not None and q_disc.discount_nis > 0:
                    club_name = q_disc.club_name
                    club_disc_nis = round(q_disc.discount_nis, 2)
                    club_disc_pct = q_disc.discount_pct
                    club_title = q_disc.title

            grand_before_club = round(
                max(0.0, subtotal_r + eff_deliv + service_fee + small_order_fee),
                2,
            ) if matched_cnt > 0 else 0.0

            eff_comp_before_club = round(
                max(0.0, (imputed_r or 0.0) + eff_deliv + service_fee + small_order_fee),
                2,
            ) if imputed_r is not None else None

            grand_total = round(
                max(0.0, grand_before_club - club_disc_nis),
                2,
            ) if matched_cnt > 0 else 0.0

            eff_comp = round(
                max(0.0, eff_comp_before_club - club_disc_nis),
                2,
            ) if eff_comp_before_club is not None else None

            badges: list[str] = []
            if wplus_saved > 0:
                badges.append(f"Wolt+ -₪{wplus_saved:.0f}")
            if v.cibus_accepted:
                badges.append("Cibus")
            if v.zero_markup:
                badges.append("מחירי סניף")
            if promo_r >= 2.0:
                badges.append(f"מבצעי פריטים -₪{promo_r:.1f}")
            if v.is_surge:
                badges.append("עומס (Surge)")

            summaries.append(
                InstantVenueSummary(
                    venue_id=v.venue_id,
                    platform=v.platform,
                    platform_label=v.platform_label,
                    venue_type=v.venue_type,
                    slug=v.slug,
                    brand_key=v.brand_key,
                    name=v.name,
                    url=v.url,
                    address=v.address,
                    eta_min=v.eta_min,
                    eta_max=v.eta_max,
                    eta_label=v.eta_label,
                    is_open=v.is_open,
                    open_status=v.open_status,
                    rating=v.rating,
                    rating_volume=v.rating_volume,
                    distance_m=v.distance_m,
                    wolt_plus_eligible=v.wolt_plus_eligible,
                    zero_markup=v.zero_markup,
                    cibus_accepted=v.cibus_accepted,
                    is_surge=v.is_surge,
                    promotions=v.promotions,
                    direct_chain_id=v.direct_chain_id,
                    matched_count=matched_cnt,
                    missing_count=len(missing_names),
                    substitute_count=substitute_cnt,
                    is_complete=(matched_cnt == total_items and total_items > 0),
                    coverage_pct=cov_pct,
                    missing_items=missing_names,
                    items_subtotal_nis=subtotal_r,
                    normalized_basket_nis=norm_r,
                    imputed_full_basket_nis=imputed_r,
                    item_promo_savings_nis=promo_r,
                    raw_delivery_fee_nis=raw_deliv,
                    effective_delivery_fee_nis=eff_deliv,
                    wolt_plus_saved_nis=wplus_saved,
                    service_fee_nis=service_fee,
                    small_order_fee_nis=small_order_fee,
                    min_order_nis=v.min_order_nis,
                    meets_min_order=meets_min,
                    can_checkout=can_checkout,
                    min_order_gap_nis=min_order_gap,
                    free_delivery_threshold_nis=v.free_delivery_threshold_nis,
                    club_name=club_name,
                    club_discount_nis=club_disc_nis,
                    club_discount_pct=club_disc_pct,
                    club_offer_title=club_title,
                    grand_total_before_club_nis=grand_before_club,
                    effective_comparable_before_club_nis=eff_comp_before_club,
                    grand_total_nis=grand_total,
                    effective_comparable_total_nis=eff_comp,
                    badges=badges,
                )
            )

        # Compute convenience value_score (0–100) balancing price, speed, and coverage
        valid_comp = [s.effective_comparable_total_nis for s in summaries if s.effective_comparable_total_nis and s.matched_count > 0]
        min_comp = min(valid_comp) if valid_comp else 1.0
        max_comp = max(valid_comp) if valid_comp else 1.0
        for s in summaries:
            if s.matched_count == 0 or s.effective_comparable_total_nis is None:
                s.value_score = 0.0
                continue
            price_norm = 1.0 if max_comp == min_comp else max(0.0, 1.0 - (s.effective_comparable_total_nis - min_comp) / max(max_comp - min_comp, 1.0))
            eta_mid = ((s.eta_min or 45) + (s.eta_max or 60)) / 2.0
            speed_norm = max(0.0, min(1.0, (120.0 - eta_mid) / 105.0))
            cov_norm = s.coverage_pct / 100.0
            open_mult = 1.0 if s.is_open else 0.65
            s.value_score = round((price_norm * 50.0 + cov_norm * 30.0 + speed_norm * 20.0) * open_mult, 1)

        # Fulfillment-first ranking tiers:
        # Tier 0: Open + Complete (0 missing) + Orderable (meets hard min or Wolt small-order fee)
        # Tier 1: Open + Complete (0 missing) + Reachable min-order gap (<= max(60 NIS, 50% of subtotal))
        # Tier 2: Open + Partial + Orderable (strictly ordered by fewest missing items, then total)
        # Tier 3: Open + Unreachable hard min order (complete before partial, fewest missing, then total)
        # Tier 4: Closed stores (complete before partial, fewest missing, then total)
        # Tier 5: Zero matches
        def _fulfillment_tier(s: InstantVenueSummary) -> int:
            if s.matched_count == 0:
                return 5
            if not s.is_open:
                return 4
            if s.missing_count == 0:
                if s.can_checkout:
                    return 0
                if s.min_order_gap_nis <= max(60.0, s.items_subtotal_nis * 0.5):
                    return 1
                return 3
            return 2 if s.can_checkout else 3

        # Sort summaries per requested mode (fulfillment-first so incomplete stores never beat complete ones!)
        def _sort_key(s: InstantVenueSummary) -> tuple[Any, ...]:
            tier = _fulfillment_tier(s)
            comp_tot = s.effective_comparable_total_nis if s.effective_comparable_total_nis is not None else 1e9
            if sort_by == "fastest":
                # Keep complete-before-partial and open-before-closed, then sort by ETA
                return (
                    tier,
                    s.missing_count,
                    s.eta_min if s.eta_min is not None else 999,
                    s.eta_max if s.eta_max is not None else 999,
                    comp_tot,
                )
            if sort_by == "coverage":
                return (
                    0 if s.matched_count > 0 else 1,
                    s.missing_count,
                    0 if s.is_open else 1,
                    0 if s.can_checkout else 1,
                    comp_tot,
                )
            if sort_by == "subtotal":
                return (
                    tier,
                    s.missing_count,
                    s.items_subtotal_nis if s.matched_count > 0 else 1e9,
                )
            # default: "value" (complete & orderable first, then fewest missing, then lowest comparable total)
            return (tier, s.missing_count, comp_tot)

        # Determine awards using strict fulfillment-first pools
        matched_all = [s for s in summaries if s.matched_count > 0]
        if matched_all:
            best_tier = min(_fulfillment_tier(s) for s in matched_all)
            top_tier_pool = [s for s in matched_all if _fulfillment_tier(s) == best_tier]
            best_missing_in_pool = min(s.missing_count for s in top_tier_pool)
            award_pool = [s for s in top_tier_pool if s.missing_count == best_missing_in_pool]
        else:
            award_pool = []

        best_value = min(
            award_pool,
            key=lambda s: (s.effective_comparable_total_nis if s.effective_comparable_total_nis is not None else 1e9, s.missing_count),
        ) if award_pool else None

        fastest = min(
            [s for s in award_pool if s.eta_min is not None] or award_pool,
            key=lambda s: (
                s.eta_min if s.eta_min is not None else 999,
                s.eta_max if s.eta_max is not None else 999,
                s.effective_comparable_total_nis if s.effective_comparable_total_nis is not None else 1e9,
            ),
        ) if award_pool else None

        best_coverage = max(
            [s for s in matched_all if s.is_open] or matched_all,
            key=lambda s: (s.matched_count, 1 if s.can_checkout else 0, -(s.effective_comparable_total_nis or 1e9)),
        ) if matched_all else None

        if best_value:
            best_value.badges.insert(0, "★ הכי משתלם (סל מלא)" if best_value.missing_count == 0 else f"★ הטוב ביותר ({best_value.matched_count}/{total_items})")
        if fastest:
            fastest.badges.insert(0 if fastest != best_value else 1, "⚡ הכי מהיר")

        summaries.sort(key=_sort_key)

        # Step 6: Head-to-head Wolt vs Yango Deli summary (only compare fairly; expose coverage counts!)
        wolt_vs_yango: dict[str, Any] | None = None
        best_wolt = next((s for s in summaries if s.platform == "wolt" and s.matched_count > 0), None)
        yango_sum = next((s for s in summaries if s.platform == "yango_deli" and s.matched_count > 0), None)
        if best_wolt and yango_sum and best_wolt.effective_comparable_total_nis and yango_sum.effective_comparable_total_nis:
            diff = round(best_wolt.effective_comparable_total_nis - yango_sum.effective_comparable_total_nis, 2)
            # If one has strictly better coverage (e.g. 5/5 vs 4/5), reflect coverage advantage cleanly
            if best_wolt.missing_count != yango_sum.missing_count:
                winner_plat = "wolt" if best_wolt.missing_count < yango_sum.missing_count else "yango_deli"
            else:
                winner_plat = "yango_deli" if diff > 0.5 else ("wolt" if diff < -0.5 else "tie")
            wolt_vs_yango = {
                "winner": winner_plat,
                "diff_nis": abs(diff),
                "same_coverage": best_wolt.missing_count == yango_sum.missing_count,
                "wolt_venue_name": best_wolt.name,
                "wolt_total_nis": best_wolt.effective_comparable_total_nis,
                "wolt_before_club_nis": best_wolt.effective_comparable_before_club_nis,
                "wolt_club_discount_nis": best_wolt.club_discount_nis,
                "wolt_eta": best_wolt.eta_label,
                "wolt_matched": best_wolt.matched_count,
                "wolt_missing": best_wolt.missing_count,
                "yango_venue_name": yango_sum.name,
                "yango_total_nis": yango_sum.effective_comparable_total_nis,
                "yango_before_club_nis": yango_sum.effective_comparable_before_club_nis,
                "yango_eta": yango_sum.eta_label,
                "yango_matched": yango_sum.matched_count,
                "yango_missing": yango_sum.missing_count,
            }

        # Step 7: Wolt vs Direct markup comparison (for chains present in BOTH Wolt and Direct)
        markup_comparisons: list[MarkupComparison] = []
        wolt_by_brand = {s.brand_key: s for s in summaries if s.platform == "wolt" and s.matched_count > 0}
        direct_by_brand = {s.brand_key: s for s in summaries if s.platform == "direct_express" and s.matched_count > 0}
        for bkey, w_sum in wolt_by_brand.items():
            d_sum = direct_by_brand.get(bkey)
            if not d_sum:
                continue
            shared_w = 0.0
            shared_d = 0.0
            shared_cnt = 0
            for item in resolved_items:
                wm = item.matches.get(w_sum.venue_id)
                dm = item.matches.get(d_sum.venue_id)
                if wm and dm:
                    shared_cnt += 1
                    shared_w += wm.price_nis * item.quantity
                    shared_d += dm.price_nis * item.quantity
            if shared_cnt >= 2 and shared_d > 0:
                markup_nis = round(shared_w - shared_d, 2)
                markup_pct = round((markup_nis / shared_d) * 100.0, 1)
                tot_diff = round(w_sum.grand_total_before_club_nis - d_sum.grand_total_before_club_nis, 2)
                if tot_diff < 0:
                    verdict = f"בוולט זול יותר ב-₪{abs(tot_diff):.2f} בסה\"כ (לפני שוברים, בזכות דמי משלוח נמוכים יותר) וגם מגיע מהר יותר"
                else:
                    verdict = f"הזמנה ישירה חוסכת ₪{tot_diff:.2f} בסה\"כ (פער מחירי מוצרים בוולט: {markup_pct:+.1f}%)"
                markup_comparisons.append(
                    MarkupComparison(
                        brand_key=bkey,
                        brand_label=d_sum.name.split("|")[0].strip(),
                        wolt_venue_id=w_sum.venue_id,
                        wolt_venue_name=w_sum.name,
                        direct_venue_id=d_sum.venue_id,
                        direct_venue_name=d_sum.name,
                        shared_items_count=shared_cnt,
                        wolt_items_total_nis=round(shared_w, 2),
                        direct_items_total_nis=round(shared_d, 2),
                        items_markup_nis=markup_nis,
                        items_markup_pct=markup_pct,
                        wolt_grand_total_nis=w_sum.grand_total_before_club_nis,
                        direct_grand_total_nis=d_sum.grand_total_before_club_nis,
                        total_diff_nis=tot_diff,
                        wolt_eta_label=w_sum.eta_label,
                        direct_eta_label=d_sum.eta_label,
                        verdict=verdict,
                    )
                )

        # Enrich scheduled_benchmark with instant convenience premium vs best_value
        if scheduled_benchmark and best_value and best_value.effective_comparable_total_nis is not None:
            b_net = float(scheduled_benchmark["net_effective_total_nis"])
            prem_nis = round(best_value.effective_comparable_total_nis - b_net, 2)
            prem_pct = round((prem_nis / b_net) * 100.0, 1) if b_net > 0 else 0.0
            scheduled_benchmark["instant_premium_nis"] = prem_nis
            scheduled_benchmark["instant_premium_pct"] = prem_pct
            scheduled_benchmark["compared_against"] = best_value.name

        dietary_warnings = [f"{it.query}: {it.dietary_warning}" for it in resolved_items if it.dietary_warning]
        notes = [
            f"השוואה חיה עבור {city_label} ({len(selected_wolt)} חנויות Wolt + {'Yango Deli + ' if yango_venue else ''}{len([v for v in active_venues if v.platform == 'direct_express'])} משלוחי אקספרס ישירים).",
            "המחיר הכולל ההשוואתי כולל נרמול מחיר ליחידת מידה, השלמת חציוני לחסרים, דמי משלוח, דמי תפעול (5% עד ₪5.90 בוולט; ₪0 ביאנגו דלי), ותוספת מינימום הזמנה.",
        ]
        if wolt_plus:
            notes.append("מצב Wolt+ פעיל: דמי המשלוח בוולט אופסו בחנויות זכאיות מעל סל מינימלי (דמי תפעול עדיין חלים).")

        return InstantComparisonResult(
            city=city_label,
            lat=r_lat,
            lon=r_lon,
            wolt_plus=wolt_plus,
            total_items=total_items,
            dietary_warnings=dietary_warnings,
            best_value_venue_id=best_value.venue_id if best_value else None,
            fastest_venue_id=fastest.venue_id if fastest else None,
            best_coverage_venue_id=best_coverage.venue_id if best_coverage else None,
            wolt_vs_yango=wolt_vs_yango,
            scheduled_benchmark=scheduled_benchmark,
            markup_comparisons=markup_comparisons,
            venue_summaries=summaries,
            items=resolved_items,
            available_wolt_venues_count=len(wolt_discovered),
            notes=notes,
            duration_ms=round(overall_timer.elapsed_ms, 1),
        )
