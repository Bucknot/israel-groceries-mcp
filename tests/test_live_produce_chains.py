"""Live smoke tests for the 7 Israeli produce chain adapters (opt-in via GROCERIES_LIVE_TESTS=1)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from groceries_mcp.adapters import (
    AdonLeonProvider,
    CarmellaProvider,
    FreshukProvider,
    MeshekMellerProvider,
    NoyHasadeProvider,
    ProviderRegistry,
    ShookitProvider,
    TzahileProvider,
)
from groceries_mcp.config import GroceriesConfig
from groceries_mcp.models import ChainCategory
from groceries_mcp.preferences import GroceryMemory
from groceries_mcp.security import SessionStore

pytestmark = pytest.mark.skipif(
    os.environ.get("GROCERIES_LIVE_TESTS") != "1",
    reason="Set GROCERIES_LIVE_TESTS=1 to run live produce chain smoke tests.",
)


@pytest.mark.asyncio
async def test_live_produce_basket_all_7_chains(tmp_path: Path) -> None:
    cfg = GroceriesConfig(
        state_dir=tmp_path,
        sessions_dir=tmp_path / "sessions",
        logs_dir=tmp_path / "logs",
        db_path=tmp_path / "groceries.db",
        food_mcp_sessions_dir=tmp_path / "food_sessions",
    )
    sessions = SessionStore(cfg.sessions_dir)
    memory = GroceryMemory(cfg.db_path)
    reg = ProviderRegistry()
    for cls in (
        FreshukProvider,
        AdonLeonProvider,
        NoyHasadeProvider,
        MeshekMellerProvider,
        TzahileProvider,
        CarmellaProvider,
        ShookitProvider,
    ):
        reg.register(cls(cfg, sessions))

    res = await reg.resolve_basket(
        ["עגבניות", "מלפפונים", "בננות", "אבוקדו", "כוסברה"],
        memory=memory,
        category=ChainCategory.PRODUCE,
    )
    assert len(res.chain_summaries) == 7
    matched_chains = [s for s in res.chain_summaries if s.matched_count >= 3]
    assert len(matched_chains) >= 5, f"Expected >=5 produce chains matching >=3/5 items, got: {res.chain_summaries}"
    for s in res.chain_summaries:
        if s.matched_count > 0:
            assert s.estimated_subtotal_nis > 0
            assert s.delivery_fee_nis is not None
