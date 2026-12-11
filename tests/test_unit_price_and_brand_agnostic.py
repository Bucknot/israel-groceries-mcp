"""Tests for brand-agnostic vs. exact-brand comparison and pure cheapest price-per-gram ranking."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from groceries_mcp.adapters.base import (
    compute_unit_price,
    detect_specified_brand,
    sort_product_matches,
)
from groceries_mcp.adapters.rami_levy import RamiLevyProvider
from groceries_mcp.adapters.registry import ProviderRegistry
from groceries_mcp.adapters.shufersal import ShufersalProvider
from groceries_mcp.config import GroceriesConfig
from groceries_mcp.models import ChainId, ProductMatch
from groceries_mcp.preferences import GroceryMemory
from groceries_mcp.security import SessionStore


def _make_config(tmp_path: Path) -> GroceriesConfig:
    sessions = tmp_path / "sessions"
    logs = tmp_path / "logs"
    sessions.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    return GroceriesConfig(
        state_dir=tmp_path,
        sessions_dir=sessions,
        logs_dir=logs,
        db_path=tmp_path / "groceries.db",
        food_mcp_sessions_dir=tmp_path / "food_sessions",
        supermcp_enabled=False,
    )


def test_detect_specified_brand() -> None:
    assert detect_specified_brand("קטשופ היינץ") == "היינץ"
    assert detect_specified_brand("קוטג' תנובה 5%") == "תנובה"
    assert detect_specified_brand("טחינה - הר הברכה") == "הר הברכה"
    assert detect_specified_brand("נייר טואלט לילי") == "לילי"
    assert detect_specified_brand("טיטולים האגיס פרידום דריי מידה 5+") == "האגיס"
    # Unbranded items must return None
    assert detect_specified_brand("חלב 3%") is None
    assert detect_specified_brand("פרכיות אורז מלא") is None
    assert detect_specified_brand("אורז בסמטי") is None
    assert detect_specified_brand("כוסמת") is None
    assert detect_specified_brand("שמן קנולה") is None


def test_compute_unit_price_structured_and_regex() -> None:
    # Structured weight in grams: 17.6 NIS / 750g = 2.35 NIS / 100g
    up, base, pack, label = compute_unit_price(17.6, weight_value="750", weight_uom="גרם")
    assert up == 2.35
    assert base == "100g"
    assert pack == 750.0
    assert "100 גרם" in (label or "")

    # Multi-pack from name: 5*30 גרם = 150g at 15 NIS = 10.0 NIS / 100g
    up, base, pack, _ = compute_unit_price(15.0, name="קורנפלקס אלופים 5*30 גרם")
    assert up == 10.0
    assert base == "100g"
    assert pack == 150.0

    # Liquids: 1 liter at 10 NIS = 1.0 NIS / 100ml
    up, base, pack, _ = compute_unit_price(10.0, name="שמן קנולה 1 ליטר")
    assert up == 1.0
    assert base == "100ml"
    assert pack == 1000.0

    # Weighted produce: 8.9 NIS/kg = 0.89 NIS / 100g
    up, base, pack, _ = compute_unit_price(8.9, name="עגבניה", selling_method="weight")
    assert up == 0.89
    assert base == "100g"
    assert pack == 1000.0

    # Count items: 32 rolls at 32 NIS = 1.0 NIS / unit
    up, base, pack, _ = compute_unit_price(32.0, name="נייר טואלט לילי 32 גלילים")
    assert up == 1.0
    assert base == "unit"
    assert pack == 32.0


def test_sort_product_matches_prefers_pure_cheapest_per_gram() -> None:
    """1kg at 14 NIS (1.40/100g) must beat 500g at 8 NIS (1.60/100g) under pure cheapest per gram."""
    small = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="1",
        name="כוסמת 500 גרם",
        price_nis=8.0,
        unit_price_nis=1.60,
        unit_price_base="100g",
        pack_size_base=500.0,
        match_score=90.0,
    )
    large = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="2",
        name="כוסמת 1 ק\"ג",
        price_nis=14.0,
        unit_price_nis=1.40,
        unit_price_base="100g",
        pack_size_base=1000.0,
        match_score=88.0,
    )
    ranked = sort_product_matches([small, large])
    assert ranked[0].sku == "2"


@pytest.mark.asyncio
async def test_resolve_basket_brand_agnostic_vs_branded_and_normalized_unit_total(tmp_path: Path) -> None:
    """Branded items propagate barcode across chains; unbranded items stay brand-agnostic and compare by NIS/gram."""
    cfg = _make_config(tmp_path)
    mem = GroceryMemory(cfg.db_path)
    reg = ProviderRegistry(max_concurrency=4, supermcp=None)

    received_shufersal_barcodes: dict[str, str | None] = {}

    class StubRami(RamiLevyProvider):
        async def search_products(self, query: str, **kwargs: Any) -> list[ProductMatch]:
            if "היינץ" in query:
                return [
                    ProductMatch(
                        chain=ChainId.RAMI_LEVY,
                        sku="rl_heinz",
                        name="קטשופ היינץ 910 גרם",
                        price_nis=15.0,
                        barcode="8715700419718",
                        unit_price_nis=1.65,
                        unit_price_base="100g",
                        pack_size_base=910.0,
                        match_score=95.0,
                    )
                ]
            # Unbranded buckwheat: 500g for 9.0 NIS (1.80 / 100g)
            return [
                ProductMatch(
                    chain=ChainId.RAMI_LEVY,
                    sku="rl_buck",
                    name="כוסמת 500 גרם רמי לוי",
                    price_nis=9.0,
                    barcode="7290000111111",
                    unit_price_nis=1.80,
                    unit_price_base="100g",
                    pack_size_base=500.0,
                    match_score=95.0,
                )
            ]

    class StubShufersal(ShufersalProvider):
        async def search_products(self, query: str, **kwargs: Any) -> list[ProductMatch]:
            received_shufersal_barcodes[query] = kwargs.get("barcode")
            if "היינץ" in query:
                return [
                    ProductMatch(
                        chain=ChainId.SHUFERSAL,
                        sku="sh_heinz",
                        name="קטשופ היינץ 910 גרם",
                        price_nis=15.0,
                        barcode="8715700419718",
                        unit_price_nis=1.65,
                        unit_price_base="100g",
                        pack_size_base=910.0,
                        match_score=100.0,
                    )
                ]
            # Unbranded buckwheat: 1kg for 14.0 NIS (1.40 / 100g) — higher pack price, CHEAPER per gram!
            return [
                ProductMatch(
                    chain=ChainId.SHUFERSAL,
                    sku="sh_buck",
                    name="כוסמת 1 ק\"ג שופרסל",
                    price_nis=14.0,
                    barcode="7290000222222",
                    unit_price_nis=1.40,
                    unit_price_base="100g",
                    pack_size_base=1000.0,
                    match_score=95.0,
                )
            ]

    reg.register(StubRami(cfg, SessionStore(cfg.sessions_dir)))
    reg.register(StubShufersal(cfg, SessionStore(cfg.sessions_dir)))

    res = await reg.resolve_basket(["קטשופ היינץ", "כוסמת"], memory=mem, use_memory=False)

    by_q = {it.query: it for it in res.items}
    assert by_q["קטשופ היינץ"].brand_specified is True
    assert by_q["כוסמת"].brand_specified is False

    # Branded item MUST propagate exact barcode to Shufersal
    assert received_shufersal_barcodes["קטשופ היינץ"] == "8715700419718"
    # Unbranded item MUST NOT propagate Rami Levy's barcode to Shufersal!
    assert received_shufersal_barcodes["כוסמת"] is None

    # Shufersal has higher raw checkout subtotal (29 vs 24) because 1kg vs 500g,
    # BUT Shufersal wins cheapest_unit_price_chain (pure cheapest per gram: 1.40 vs 1.80 / 100g)!
    assert res.cheapest_complete_chain == "rami_levy"
    assert res.cheapest_unit_price_chain == "shufersal"
    s_map = {s.chain.value: s for s in res.chain_summaries}
    assert s_map["shufersal"].normalized_basket_nis < s_map["rami_levy"].normalized_basket_nis
