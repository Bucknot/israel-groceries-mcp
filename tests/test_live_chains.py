"""Live catalog + batch basket resolution tests against real Israeli supermarket APIs + SuperMCP."""

from __future__ import annotations

from pathlib import Path

import pytest

from groceries_mcp.adapters import (
    CarrefourProvider,
    FreshmarketProvider,
    HaziHinamProvider,
    ProviderRegistry,
    RamiLevyProvider,
    ShufersalProvider,
    SuperYudaProvider,
    TivTaamProvider,
    VictoryProvider,
    WoltMarketProvider,
    YochananofProvider,
)
from groceries_mcp.config import GroceriesConfig
from groceries_mcp.models import CartItemRequest
from groceries_mcp.observability import TraceLogger, new_trace_id
from groceries_mcp.preferences import GroceryMemory
from groceries_mcp.security import SessionStore
from groceries_mcp.supermcp_client import SuperMcpClient


def _make_stack(tmp_path: Path) -> tuple[ProviderRegistry, GroceryMemory, TraceLogger]:
    cfg = GroceriesConfig(
        state_dir=tmp_path,
        sessions_dir=tmp_path / "sessions",
        logs_dir=tmp_path / "logs",
        db_path=tmp_path / "groceries.db",
        food_mcp_sessions_dir=tmp_path / "food_sessions",
    )
    tracer = TraceLogger(cfg.logs_dir)
    sessions = SessionStore(cfg.sessions_dir)
    memory = GroceryMemory(cfg.db_path)
    supermcp = SuperMcpClient(tracer=tracer)
    reg = ProviderRegistry(max_concurrency=10, supermcp=supermcp, tracer=tracer)
    reg.register(RamiLevyProvider(cfg, sessions))
    reg.register(ShufersalProvider(cfg, sessions))
    reg.register(TivTaamProvider(cfg, sessions))
    reg.register(WoltMarketProvider(cfg, sessions))
    reg.register(VictoryProvider(cfg, sessions))
    reg.register(YochananofProvider(cfg, sessions))
    reg.register(FreshmarketProvider(cfg, sessions))
    reg.register(SuperYudaProvider(cfg, sessions))
    reg.register(CarrefourProvider(cfg, sessions, supermcp))
    reg.register(HaziHinamProvider(cfg, sessions, supermcp))
    return reg, memory, tracer


@pytest.mark.asyncio
async def test_live_search_all_ten_chains(tmp_path: Path) -> None:
    reg, _, _ = _make_stack(tmp_path)
    results = await reg.search_all("חלב 3%", limit=2)
    assert set(results.keys()) == {
        "rami_levy",
        "shufersal",
        "tiv_taam",
        "wolt_market",
        "victory",
        "yochananof",
        "freshmarket",
        "super_yuda",
        "carrefour",
        "hazi_hinam",
    }
    for chain, matches in results.items():
        assert len(matches) >= 1, f"Expected live results from {chain}"
        assert matches[0].sku
        assert matches[0].price_nis > 0


@pytest.mark.asyncio
async def test_live_victory_and_yochananof_staples(tmp_path: Path) -> None:
    reg, _, _ = _make_stack(tmp_path)

    for chain_name in ("victory", "yochananof"):
        provider = reg.get(chain_name)

        bananas = await provider.search_products("בננות", limit=3)
        assert bananas, f"{chain_name}: expected banana match"
        assert bananas[0].selling_method == "weight", f"{chain_name}: expected weighted produce, got {bananas[0]}"

        emek = await provider.search_products("גבינה צהובה עמק", preferred_brand="עמק", limit=3)
        assert emek, f"{chain_name}: expected Emek cheese match"
        assert "עמק" in emek[0].name or (emek[0].brand and "עמק" in emek[0].brand)

        by_bc = await provider.search_products("גבינה צהובה עמק", barcode="7290000057118", limit=2)
        assert by_bc, f"{chain_name}: expected barcode match"
        assert by_bc[0].barcode == "7290000057118"
        assert by_bc[0].match_score >= 99.0

        fill = await provider.fill_cart(
            [CartItemRequest(sku=emek[0].sku, query="גבינה צהובה עמק", name=emek[0].name, quantity=1)]
        )
        assert fill.synced_to_store is False
        assert fill.mode == "browser_handoff"
        assert len(fill.lines) == 1
        assert fill.checkout_url.startswith("https://")
        assert fill.lines[0].product_url and fill.lines[0].product_url.startswith("https://")


@pytest.mark.asyncio
async def test_live_freshmarket_and_super_yuda_staples(tmp_path: Path) -> None:
    reg, _, _ = _make_stack(tmp_path)

    for chain_name in ("freshmarket", "super_yuda"):
        provider = reg.get(chain_name)

        emek = await provider.search_products("גבינה צהובה עמק", preferred_brand="עמק", limit=3)
        assert emek, f"{chain_name}: expected Emek cheese match"
        assert "עמק" in emek[0].name or (emek[0].brand and "עמק" in emek[0].brand)

        milk = await provider.search_products("חלב 3%", limit=3)
        assert milk and milk[0].price_nis > 0

        fill = await provider.fill_cart(
            [CartItemRequest(sku=emek[0].sku, query="גבינה צהובה עמק", name=emek[0].name, quantity=1)]
        )
        assert fill.synced_to_store is False
        assert fill.mode == "browser_handoff"
        assert len(fill.lines) == 1
        assert fill.checkout_url.startswith("https://")


@pytest.mark.asyncio
async def test_live_carrefour_and_hazi_hinam_via_supermcp(tmp_path: Path) -> None:
    reg, _, _ = _make_stack(tmp_path)
    for chain_name in ("carrefour", "hazi_hinam"):
        provider = reg.get(chain_name)
        hits = await provider.search_products("גבינה צהובה עמק 28% 200 גרם", preferred_brand="עמק", limit=2)
        assert hits, f"{chain_name}: expected SuperMCP price hit"
        assert hits[0].price_nis > 0
        assert hits[0].extra.get("source") == "supermcp_official_feed"

        fill = await provider.fill_cart([CartItemRequest(query="גבינה צהובה עמק 28% 200 גרם", quantity=1)])
        assert fill.mode == "browser_handoff"
        assert fill.synced_to_store is False
        assert len(fill.lines) == 1
        assert fill.checkout_url.startswith("https://")


@pytest.mark.asyncio
async def test_live_batch_basket_resolution_delivery_fees_and_traces(tmp_path: Path) -> None:
    reg, mem, tracer = _make_stack(tmp_path)
    tid = new_trace_id()
    res = await reg.resolve_basket(["חלב 3% x2", "קוטג' 5%"], memory=mem, trace_id=tid)
    assert res.total_items == 2
    assert len(res.chain_summaries) == 10
    assert res.cheapest_complete_chain is not None
    assert res.cheapest_delivered_chain is not None
    assert res.trace_id == tid

    # Verify SuperMCP enriched real Givatayim delivery fees onto multiple chains
    enriched = [s for s in res.chain_summaries if s.delivery_fee_nis is not None]
    assert len(enriched) >= 5, f"Expected >=5 chains with SuperMCP delivery fees, got {len(enriched)}"
    for s in enriched:
        if s.matched_count > 0:
            assert s.estimated_total_with_delivery_nis is not None
            assert s.estimated_total_with_delivery_nis >= s.estimated_subtotal_nis

    # Verify structured trace log captured item-level + summary + supermcp events
    events = tracer.read_recent(limit=50, trace_id=tid)
    ev_types = {e["event"] for e in events}
    assert "resolve.item" in ev_types
    assert "resolve.summary" in ev_types
    assert "supermcp.delivery_terms" in ev_types

    # Verify browser handoff cart_fill works cleanly without auth tokens
    top_chain = res.cheapest_complete_chain
    items = [
        CartItemRequest(
            sku=it.matches[top_chain].sku,
            name=it.matches[top_chain].name,
            quantity=it.quantity,
        )
        for it in res.items
        if top_chain in it.matches
    ]
    fill = await reg.get(top_chain).fill_cart(items)
    assert fill.synced_to_store is False
    assert fill.mode == "browser_handoff"
    assert len(fill.lines) == len(items)
    assert fill.checkout_url.startswith("https://")
