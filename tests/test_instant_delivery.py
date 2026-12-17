"""Unit tests for the instant grocery delivery comparison engine (Wolt, Yango Deli & Direct Express)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from groceries_mcp.config import GroceriesConfig
from groceries_mcp.instant import (
    InstantComparisonEngine,
    InstantProductMatch,
    InstantVenue,
    _classify_wolt_venue,
    compute_wolt_fees,
    parse_eta_range,
    resolve_city_coords,
)
from groceries_mcp.preferences import GroceryMemory


def test_resolve_city_coords() -> None:
    lat, lon, label = resolve_city_coords("גבעתיים")
    assert round(lat, 2) == 32.07
    assert round(lon, 2) == 34.81
    assert label == "גבעתיים"

    lat2, lon2, label2 = resolve_city_coords("Tel Aviv")
    assert round(lat2, 2) == 32.09
    assert label2 == "תל אביב"

    lat3, lon3, label3 = resolve_city_coords("Custom", lat=32.111, lon=34.822)
    assert (lat3, lon3, label3) == (32.111, 34.822, "Custom")


def test_parse_eta_range() -> None:
    assert parse_eta_range("15-25") == (15, 25)
    assert parse_eta_range("10–35 דקות") == (10, 35)
    assert parse_eta_range("40-50 דק׳") == (40, 50)
    assert parse_eta_range("20") == (20, 30)
    assert parse_eta_range(None) == (None, None)


def test_compute_wolt_fees_standard_and_wolt_plus() -> None:
    spec = {
        "base_price": 1000,
        "distance_ranges": [
            {"min": 0, "max": 1000, "a": 0, "b": 0.0},
            {"min": 1000, "max": 2000, "a": 200, "b": 0.0},
            {"min": 2000, "max": 3000, "a": 400, "b": 0.0},
        ],
    }
    # 100 NIS basket at 1200m straight line (~1500m route -> +2 NIS)
    raw, eff, saved, svc, small = compute_wolt_fees(
        100.0, distance_m=1200, pricing_spec=spec, min_order_nis=70.0, wolt_plus=False
    )
    assert raw == 12.0
    assert eff == 12.0
    assert saved == 0.0
    assert svc == 5.0  # 5% of 100
    assert small == 0.0

    # With Wolt+ enabled -> 0 delivery, service fee capped at 5.90 for 200 NIS basket
    raw2, eff2, saved2, svc2, small2 = compute_wolt_fees(
        200.0, distance_m=1200, pricing_spec=spec, min_order_nis=70.0, wolt_plus=True
    )
    assert raw2 == 12.0
    assert eff2 == 0.0
    assert saved2 == 12.0
    assert svc2 == 5.9
    assert small2 == 0.0

    # Below 70 NIS min order -> incurs small-order fee & no Wolt+ waiver
    raw3, eff3, saved3, svc3, small3 = compute_wolt_fees(
        50.0, distance_m=500, pricing_spec=spec, min_order_nis=70.0, wolt_plus=True
    )
    assert raw3 == 10.0
    assert eff3 == 10.0
    assert saved3 == 0.0
    assert svc3 == 2.5
    assert small3 == 20.0


def test_classify_wolt_venue() -> None:
    wm = _classify_wolt_venue({"product_line": "grocery", "slug": "wolt-market-bialik", "name": "וולט מרקט | ביאליק", "tags": ["מצרכים"]})
    assert wm is not None and wm[0] == "wolt_market" and wm[2] == "dark_store"

    ampm = _classify_wolt_venue({"product_line": "grocery", "slug": "ampm-katznelson", "name": "am:pm | כצנלסון", "tags": ["סופרמרקט"]})
    assert ampm is not None and ampm[0] == "ampm" and ampm[2] == "convenience"

    bakery = _classify_wolt_venue({"product_line": "grocery", "slug": "roladin-givataim", "name": "רולדין", "tags": ["מאפיה", "עוגה"]})
    assert bakery is None

    alcohol = _classify_wolt_venue({"product_line": "alcohol", "slug": "123-wine", "name": "יין", "tags": ["אלכוהול"]})
    assert alcohol is None


class _DummyRegistry:
    def get(self, chain: str) -> Any:
        raise KeyError(chain)


@pytest.mark.asyncio
async def test_instant_engine_wolt_vs_yango_and_markup(tmp_path: Path) -> None:
    cfg = GroceriesConfig(
        state_dir=tmp_path,
        sessions_dir=tmp_path / "s",
        logs_dir=tmp_path / "l",
        db_path=tmp_path / "g.db",
        food_mcp_sessions_dir=tmp_path / "f",
    )
    mem = GroceryMemory(cfg.db_path)
    engine = InstantComparisonEngine(config=cfg, registry=_DummyRegistry(), memory=mem)

    v_wolt_tt = InstantVenue(
        venue_id="wolt:tiv-taam-sirkin",
        platform="wolt",
        platform_label="Wolt",
        venue_type="supermarket",
        slug="tiv-taam-sirkin",
        brand_key="tiv_taam",
        name="טיב טעם | סירקין",
        eta_min=20,
        eta_max=30,
        eta_label="20–30 דק׳",
        distance_m=600,
        delivery_fee_nis=10.0,
        min_order_nis=70.0,
        wolt_plus_eligible=True,
        url="https://wolt.com/he/isr/tel-aviv/venue/tiv-taam-sirkin",
    )
    v_yango = InstantVenue(
        venue_id="yango:435417",
        platform="yango_deli",
        platform_label="Yango Deli",
        venue_type="dark_store",
        slug="435417",
        brand_key="yango_deli",
        name="יאנגו דלי | Yango Deli",
        eta_min=10,
        eta_max=20,
        eta_label="10–20 דקות",
        delivery_fee_nis=0.0,
        min_order_nis=99.0,
        free_delivery_threshold_nis=99.0,
        cibus_accepted=True,
        url="https://deli.yango.com/he-il",
    )
    v_direct_tt = InstantVenue(
        venue_id="direct:tiv_taam",
        platform="direct_express",
        platform_label="Direct Express",
        venue_type="supermarket",
        slug="tiv_taam",
        brand_key="tiv_taam",
        name="טיב טעם בקליק | אקספרס ישיר",
        eta_min=90,
        eta_max=150,
        eta_label="אקספרס ~2 שעות",
        delivery_fee_nis=29.9,
        min_order_nis=300.0,
        url="https://www.tivtaam.co.il/",
    )

    async def fake_discover(*_a: Any, **_kw: Any) -> list[InstantVenue]:
        return [v_wolt_tt]

    async def fake_enrich(v: InstantVenue, *_a: Any, **_kw: Any) -> InstantVenue:
        return v

    async def fake_yango_status(*_a: Any, **_kw: Any) -> InstantVenue:
        return v_yango

    engine.wolt.discover_venues = fake_discover  # type: ignore[method-assign]
    engine.wolt.enrich_venue_dynamic = fake_enrich  # type: ignore[method-assign]
    engine.yango.get_venue_status = fake_yango_status  # type: ignore[method-assign]
    engine._build_direct_venues = lambda include_good_pharm=False: [v_direct_tt]  # type: ignore[method-assign]

    prices = {
        ("wolt:tiv-taam-sirkin", "חלב 3%"): 8.5,
        ("wolt:tiv-taam-sirkin", "ביצים L"): 16.0,
        ("yango:435417", "חלב 3%"): 7.35,
        ("yango:435417", "ביצים L"): 14.54,
        ("direct:tiv_taam", "חלב 3%"): 7.5,
        ("direct:tiv_taam", "ביצים L"): 15.0,
    }

    async def fake_search(venue: InstantVenue, query: str, *_a: Any, **_kw: Any) -> list[InstantProductMatch]:
        p = prices.get((venue.venue_id, query))
        if p is None:
            return []
        return [
            InstantProductMatch(
                venue_id=venue.venue_id,
                platform=venue.platform,
                sku=f"sku-{query}",
                name=query,
                price_nis=p,
                match_score=95.0,
            )
        ]

    engine._search_venue = fake_search  # type: ignore[method-assign]

    res = await engine.compare_basket(
        ["חלב 3% x10", "ביצים L x2"],
        city="גבעתיים",
        wolt_plus=False,
        include_scheduled_benchmark=False,
        apply_discounts=False,
    )
    assert res.total_items == 2
    assert res.best_value_venue_id == "yango:435417"
    assert res.fastest_venue_id == "yango:435417"
    assert res.wolt_vs_yango is not None
    assert res.wolt_vs_yango["winner"] == "yango_deli"
    assert len(res.markup_comparisons) == 1
    mc = res.markup_comparisons[0]
    assert mc.brand_key == "tiv_taam"
    assert mc.items_markup_nis > 0
    assert mc.items_markup_pct > 0


@pytest.mark.asyncio
async def test_instant_complete_basket_always_beats_cheaper_partial_and_surfaces_substitutes(tmp_path: Path) -> None:
    """A store missing 1/5 items MUST NOT win best_value or fastest over a 5/5 store,
    even when the 4/5 store is cheaper. Exact-brand misses should surface smart substitutes."""
    cfg = GroceriesConfig(
        state_dir=tmp_path,
        sessions_dir=tmp_path / "s",
        logs_dir=tmp_path / "l",
        db_path=tmp_path / "g.db",
        food_mcp_sessions_dir=tmp_path / "f",
    )
    mem = GroceryMemory(cfg.db_path)
    engine = InstantComparisonEngine(config=cfg, registry=_DummyRegistry(), memory=mem)

    v_partial_cheap = InstantVenue(
        venue_id="wolt:cheap-partial",
        platform="wolt",
        platform_label="Wolt",
        venue_type="supermarket",
        slug="cheap-partial",
        brand_key="ampm",
        name="am:pm | זול אבל חסר פריט",
        eta_min=12,
        eta_max=20,
        eta_label="12–20 דק׳",
        distance_m=300,
        delivery_fee_nis=10.0,
        min_order_nis=70.0,
        url="https://wolt.com/he/isr/tel-aviv/venue/cheap-partial",
    )
    v_complete = InstantVenue(
        venue_id="wolt:complete-store",
        platform="wolt",
        platform_label="Wolt Market",
        venue_type="dark_store",
        slug="complete-store",
        brand_key="wolt_market",
        name="וולט מרקט | סל מלא",
        eta_min=25,
        eta_max=35,
        eta_label="25–35 דק׳",
        distance_m=900,
        delivery_fee_nis=12.0,
        min_order_nis=70.0,
        url="https://wolt.com/he/isr/tel-aviv/venue/complete-store",
    )
    v_unreachable_min = InstantVenue(
        venue_id="direct:tiv_taam",
        platform="direct_express",
        platform_label="Direct Express",
        venue_type="supermarket",
        slug="tiv_taam",
        brand_key="tiv_taam",
        name="טיב טעם ישיר | מינימום 300",
        eta_min=90,
        eta_max=150,
        eta_label="אקספרס ~2 שעות",
        delivery_fee_nis=29.9,
        min_order_nis=300.0,
        url="https://www.tivtaam.co.il/",
    )

    async def fake_discover(*_a: Any, **_kw: Any) -> list[InstantVenue]:
        return [v_partial_cheap, v_complete]

    async def fake_enrich(v: InstantVenue, *_a: Any, **_kw: Any) -> InstantVenue:
        return v

    async def fake_yango_status(*_a: Any, **_kw: Any) -> InstantVenue | None:
        return None

    engine.wolt.discover_venues = fake_discover  # type: ignore[method-assign]
    engine.wolt.enrich_venue_dynamic = fake_enrich  # type: ignore[method-assign]
    engine.yango.get_venue_status = fake_yango_status  # type: ignore[method-assign]
    engine._build_direct_venues = lambda include_good_pharm=False: [v_unreachable_min]  # type: ignore[method-assign]

    async def fake_search(
        venue: InstantVenue,
        query: str,
        *_a: Any,
        preferred_brand: str | None = None,
        **_kw: Any,
    ) -> list[InstantProductMatch]:
        # 5-item basket; cheap-partial misses exact "קוטג' תנובה 5%" but carries a brand-agnostic substitute ("קוטג' טרה 5%")
        base_prices = {
            "חלב 3%": (6.0, 7.5, 6.5),
            "לחם אחיד": (7.0, 9.0, 7.5),
            "ביצים L": (13.0, 15.0, 13.5),
            "גבינה צהובה": (18.0, 22.0, 18.0),
            "קוטג' תנובה 5%": (None, 7.5, 6.5),
        }
        # Brand-agnostic substitute lookup for "קוטג' 5%"
        if query == "קוטג' 5%" and venue.venue_id == "wolt:cheap-partial" and preferred_brand is None:
            return [
                InstantProductMatch(
                    venue_id=venue.venue_id,
                    platform=venue.platform,
                    sku="sub-tara-cottage",
                    name="קוטג' טרה 5%",
                    price_nis=6.2,
                    match_score=82.0,
                )
            ]
        row = base_prices.get(query)
        if not row:
            return []
        idx = {"wolt:cheap-partial": 0, "wolt:complete-store": 1, "direct:tiv_taam": 2}[venue.venue_id]
        p = row[idx]
        if p is None:
            return []
        return [
            InstantProductMatch(
                venue_id=venue.venue_id,
                platform=venue.platform,
                sku=f"sku-{query}-{idx}",
                name=query,
                price_nis=p,
                match_score=95.0,
            )
        ]

    engine._search_venue = fake_search  # type: ignore[method-assign]

    items = [
        {"query": "חלב 3%", "quantity": 2},
        {"query": "לחם אחיד", "quantity": 1},
        {"query": "ביצים L", "quantity": 1},
        {"query": "גבינה צהובה", "quantity": 1},
        {"query": "קוטג' תנובה 5%", "generic_query": "קוטג' 5%", "brand": "תנובה", "quantity": 1},
    ]
    res = await engine.compare_basket(
        items,
        city="גבעתיים",
        include_scheduled_benchmark=False,
        apply_discounts=False,
        allow_private_label=False,
    )
    assert res.total_items == 5
    # Complete 5/5 orderable store MUST beat cheaper & faster 4/5 store AND unreachable 300 NIS min store!
    assert res.best_value_venue_id == "wolt:complete-store"
    assert res.fastest_venue_id == "wolt:complete-store"
    assert res.venue_summaries[0].venue_id == "wolt:complete-store"
    assert res.venue_summaries[0].is_complete is True
    assert res.venue_summaries[0].missing_count == 0

    by_id = {s.venue_id: s for s in res.venue_summaries}
    assert by_id["wolt:cheap-partial"].missing_count == 1
    assert by_id["wolt:cheap-partial"].substitute_count == 1
    assert by_id["direct:tiv_taam"].can_checkout is False
    assert by_id["direct:tiv_taam"].min_order_gap_nis > 200.0

    cottage_item = next(it for it in res.items if "קוטג" in it.query)
    assert "wolt:cheap-partial" in cottage_item.missing_venues
    assert "wolt:cheap-partial" in cottage_item.substitutes
    assert cottage_item.substitutes["wolt:cheap-partial"].name == "קוטג' טרה 5%"
