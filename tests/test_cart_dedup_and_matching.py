"""Regression tests for duplicate-cart prevention, matching guards, and basket deduplication."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from groceries_mcp.adapters.base import score_product_match, sort_product_matches
from groceries_mcp.adapters.rami_levy import RamiLevyProvider
from groceries_mcp.adapters.registry import ProviderRegistry
from groceries_mcp.config import GroceriesConfig
from groceries_mcp.models import CartItemRequest, ChainId, ProductMatch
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


@pytest.mark.asyncio
async def test_rami_levy_replace_default_drops_stale_cart_items(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Default mode='replace' must NOT retain stale SKUs from prior sessions (prevents duplicate brands)."""
    cfg = _make_config(tmp_path)
    sessions = SessionStore(cfg.sessions_dir)
    # Seed a prior session with stale items (different brands of bread, TP, diapers)
    sessions.save(
        "rami_levy",
        {
            "api_key": "Bearer fake-jwt",
            "ecom_token": "fake-ecom",
            "cookie": "c=1",
            "store": "331",
            "last_cart_items": {"397356": "1", "107688": "1", "156951": "1"},
        },
    )
    provider = RamiLevyProvider(cfg, sessions)
    posted_payloads: list[dict[str, str]] = []

    async def fake_post_cart(items_map: dict[str, str]) -> dict[str, Any]:
        posted_payloads.append(dict(items_map))
        return {"price": 45.5}

    monkeypatch.setattr(provider, "_post_cart", fake_post_cart)

    res = await provider.fill_cart(
        [
            CartItemRequest(sku="397353", query="לחם אחיד", name="לחם אחיד פרוס אנג'ל", quantity=1, unit_price_nis=7.9),
            CartItemRequest(sku="407427", query="נייר טואלט לילי", name="נייר טואלט לילי 32", quantity=1, unit_price_nis=37.6),
        ]
    )

    assert res.synced_to_store is True
    assert res.total_cart_skus == 2
    assert posted_payloads == [{"397353": "1", "407427": "1"}]
    assert "397356" not in posted_payloads[0]
    assert "107688" not in posted_payloads[0]
    assert res.warnings == []
    # Saved session state reflects ONLY the new cart
    saved = sessions.load("rami_levy") or {}
    assert saved["last_cart_items"] == {"397353": "1", "407427": "1"}


@pytest.mark.asyncio
async def test_rami_levy_merge_emits_warning_and_deduplicates_request_skus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """mode='merge' warns clearly about pre-existing items, and duplicate SKUs in one call are combined."""
    cfg = _make_config(tmp_path)
    sessions = SessionStore(cfg.sessions_dir)
    sessions.save(
        "rami_levy",
        {
            "api_key": "Bearer fake-jwt",
            "ecom_token": "fake-ecom",
            "store": "331",
            "last_cart_items": {"397356": "1"},
        },
    )
    provider = RamiLevyProvider(cfg, sessions)
    posted_payloads: list[dict[str, str]] = []

    async def fake_post_cart(items_map: dict[str, str]) -> dict[str, Any]:
        posted_payloads.append(dict(items_map))
        return {"price": 60.0}

    monkeypatch.setattr(provider, "_post_cart", fake_post_cart)

    res = await provider.fill_cart(
        [
            CartItemRequest(sku="419939", query="חלב 3%", name="חלב 3%", quantity=1, unit_price_nis=6.2),
            CartItemRequest(sku="419939", query="חלב 3%", name="חלב 3%", quantity=2, unit_price_nis=6.2),
        ],
        mode="merge",
    )

    assert len(res.lines) == 1
    assert res.lines[0].quantity == 3.0
    assert res.lines[0].query == "חלב 3%"
    assert res.total_cart_skus == 2
    assert posted_payloads == [{"397356": "1", "419939": "3"}]
    assert any("pre-existing cart SKU" in w for w in res.warnings)


def test_matching_guards_block_egg_noodles_grape_juice_spray_spicy_sweet_cream() -> None:
    """Verify scoring guards prevent the mismatches observed in live production logs."""
    # 1. Eggs must NOT match egg noodles or gloves
    noodle_score = score_product_match("ביצים L", "אטריות ביצים דקות מספר 10 אוריינט 200 גרם")
    gloves_score = score_product_match("ביצים L", "כפפות ניטריל כחולות L רמי לוי")
    real_eggs_score = score_product_match("ביצים L", "ביצים 12 יח בינוני M")
    assert noodle_score < 40.0
    assert gloves_score < 40.0
    assert real_eggs_score > noodle_score

    # 2. Fresh grapes must NOT match Vitaminchik grape concentrate
    juice_score = score_product_match("ענבים", "ויטמינצ'יק ענבים 1 ליטר אסם")
    assert juice_score < 40.0

    # 3. Olive oil bottle must beat olive oil cooking spray even when spray is cheaper
    spray = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="267284",
        name='תרסיס שמן זית פאם 148 מ"ל',
        price_nis=12.7,
        match_score=score_product_match("שמן זית", 'תרסיס שמן זית פאם 148 מ"ל'),
    )
    bottle = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="403654",
        name='שמן זית כתית מעולה ספרד 750 מ"ל רמי לוי',
        price_nis=31.1,
        match_score=score_product_match("שמן זית", 'שמן זית כתית מעולה ספרד 750 מ"ל רמי לוי'),
    )
    ranked_oil = sort_product_matches([spray, bottle])
    assert ranked_oil[0].sku == "403654"

    # 4. Regular Heinz ketchup must beat spicy Heinz ketchup even when spicy is cheaper
    spicy = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="404156",
        name="קטשופ היינץ חריף 460 גרם",
        price_nis=9.8,
        match_score=score_product_match("קטשופ היינץ", "קטשופ היינץ חריף 460 גרם"),
    )
    regular = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="301058",
        name="קטשופ היינץ 910 גרם",
        price_nis=14.9,
        match_score=score_product_match("קטשופ היינץ", "קטשופ היינץ 910 גרם"),
    )
    ranked_ketchup = sort_product_matches([spicy, regular])
    assert ranked_ketchup[0].sku == "301058"

    # 5. Sour cream must NOT match sweet whipping cream
    sweet_cream_score = score_product_match("שמנת חמוצה", 'שמנת מתוקה להקצפה 32% 250 מ"ל')
    assert sweet_cream_score < 40.0


@pytest.mark.asyncio
async def test_resolve_basket_deduplicates_duplicate_input_items(tmp_path: Path) -> None:
    """Duplicate queries in raw_items are merged (quantities summed) so the basket has no duplicate lines."""
    cfg = _make_config(tmp_path)
    mem = GroceryMemory(cfg.db_path)
    reg = ProviderRegistry(max_concurrency=4, supermcp=None)

    class StubProvider(RamiLevyProvider):
        async def search_products(self, query: str, **kwargs: Any) -> list[ProductMatch]:
            return [
                ProductMatch(
                    chain=ChainId.RAMI_LEVY,
                    sku="419939",
                    name="חלב טרי 3% 1 ליטר",
                    price_nis=6.2,
                    match_score=95.0,
                    extra={"multiplication": 1},
                )
            ]

    reg.register(StubProvider(cfg, SessionStore(cfg.sessions_dir)))
    res = await reg.resolve_basket(["חלב 3%", "חלב 3% x2"], memory=mem, use_memory=False)
    assert res.total_items == 1
    assert res.items[0].quantity == 3.0
    # extra dict stripped in basket resolution for compact payloads
    assert res.items[0].matches["rami_levy"].extra == {}
