"""Regression tests for compact basket output, apples-to-apples imputed ranking,
singular `chain` param in grocery_search, and Hebrew produce/fuzzy-match fixes.
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from groceries_mcp.adapters.base import GroceryProvider, score_product_match
from groceries_mcp.adapters.registry import ProviderRegistry
from groceries_mcp.models import (
    CartFillResult,
    CartItemRequest,
    ChainCapabilities,
    ChainId,
    ChainStatus,
    ProductMatch,
)
from groceries_mcp.preferences import GroceryMemory
from groceries_mcp.server import _serialize_basket_resolution, grocery_search


def test_gamba_matches_red_pepper_high_score() -> None:
    """'גמבה' maps via PRODUCE_SINGULAR_MAP to 'פלפל אדום' and must score >= 95."""
    s = score_product_match("גמבה", "פלפל אדום", selling_method="weight")
    assert s >= 95.0, f"Expected >= 95.0 for גמבה -> פלפל אדום, got {s}"


def test_grapes_rejects_thick_bamboo_skewers() -> None:
    """'ענבים' (grapes) must NOT fuzzy-match 'עבים' (thick) in 'שיפודי עץ במבוק עבים'."""
    s = score_product_match("ענבים", "שיפודי עץ במבוק עבים (50 יח')")
    assert s <= 30.0, f"Expected <= 30.0 for ענבים -> שיפודי עץ במבוק עבים, got {s}"


class _StubProvider(GroceryProvider):
    capabilities = ChainCapabilities(catalog_api=True, barcode_lookup=True)

    def __init__(self, chain_id: ChainId, display_name: str, catalog: dict[str, list[ProductMatch]], authenticated: bool = False):
        self.chain_id = chain_id
        self.display_name = display_name
        self._catalog = catalog
        self._authenticated = authenticated

    async def status(self) -> ChainStatus:
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=self._authenticated,
            capabilities=self.capabilities,
        )

    async def search_products(self, query: str, *, barcode: str | None = None, preferred_brand: str | None = None, limit: int = 5) -> list[ProductMatch]:
        return list(self._catalog.get(query, []))[:limit]

    async def fill_cart(self, items: list[CartItemRequest], *, mode: str = "replace") -> CartFillResult:
        raise NotImplementedError

    async def get_cart(self) -> dict:
        return {}


@pytest.mark.asyncio
async def test_imputed_apples_to_apples_and_compact_serialization(tmp_path: Path) -> None:
    """A chain missing an expensive item must NOT look falsely cheaper than a fuller chain;
    and compact=True must return all chain_summaries while keeping lean SKUs for top 3 chains.
    """
    mem = GroceryMemory(tmp_path / "mem.db")
    reg = ProviderRegistry(max_concurrency=4)

    # 3 items: milk (~6₪), cheese (~20₪), diapers (~45₪)
    # Chain A (rami_levy, auth=True): has milk (7₪) + cheese (22₪), MISSING diapers -> raw 29₪, imputed 29 + 45 = 74₪
    # Chain B (shufersal): has all 3: milk (6₪) + cheese (19₪) + diapers (45₪) -> raw 70₪, imputed 70₪ (TRUE WINNER!)
    # Chain C (victory): has all 3: milk (8₪) + cheese (25₪) + diapers (50₪) -> raw 83₪, imputed 83₪
    # Chain D (tiv_taam): has all 3: milk (10₪) + cheese (30₪) + diapers (60₪) -> raw 100₪, imputed 100₪
    def _pm(chain: ChainId, sku: str, name: str, price: float) -> ProductMatch:
        return ProductMatch(
            chain=chain,
            sku=sku,
            name=name,
            price_nis=price,
            unit_price_nis=price,
            unit_price_base="unit",
            pack_size_base=1.0,
            match_score=95.0,
            product_url=f"https://example.com/{chain.value}/{sku}",
        )

    reg.register(_StubProvider(ChainId.RAMI_LEVY, "רמי לוי", {
        "חלב 3%": [_pm(ChainId.RAMI_LEVY, "1", "חלב 3%", 7.0)],
        "גבינה צהובה": [_pm(ChainId.RAMI_LEVY, "2", "גבינה צהובה", 22.0)],
    }, authenticated=True))
    reg.register(_StubProvider(ChainId.SHUFERSAL, "שופרסל", {
        "חלב 3%": [_pm(ChainId.SHUFERSAL, "10", "חלב 3%", 6.0)],
        "גבינה צהובה": [_pm(ChainId.SHUFERSAL, "20", "גבינה צהובה", 19.0)],
        "טיטולים": [_pm(ChainId.SHUFERSAL, "30", "טיטולים", 45.0)],
    }))
    reg.register(_StubProvider(ChainId.VICTORY, "ויקטורי", {
        "חלב 3%": [_pm(ChainId.VICTORY, "11", "חלב 3%", 8.0)],
        "גבינה צהובה": [_pm(ChainId.VICTORY, "21", "גבינה צהובה", 25.0)],
        "טיטולים": [_pm(ChainId.VICTORY, "31", "טיטולים", 50.0)],
    }))
    reg.register(_StubProvider(ChainId.TIV_TAAM, "טיב טעם", {
        "חלב 3%": [_pm(ChainId.TIV_TAAM, "12", "חלב 3%", 10.0)],
        "גבינה צהובה": [_pm(ChainId.TIV_TAAM, "22", "גבינה צהובה", 30.0)],
        "טיטולים": [_pm(ChainId.TIV_TAAM, "32", "טיטולים", 60.0)],
    }))

    res = await reg.resolve_basket(["חלב 3%", "גבינה צהובה", "טיטולים"], memory=mem, use_memory=False)
    # Shufersal is the true apples-to-apples winner (70₪ vs Rami Levy's imputed 79₪)
    assert res.cheapest_apples_to_apples_chain == "shufersal"
    by_chain = {s.chain.value: s for s in res.chain_summaries}
    assert by_chain["shufersal"].imputed_full_basket_nis == 70.0
    # Rami Levy missing diapers -> median of [45, 50, 60] = 50 -> 7 + 22 + 50 = 79.0
    assert by_chain["rami_levy"].imputed_full_basket_nis == 79.0

    # Compact serialization keeps ALL 4 chain_summaries, but trims items to top 3 chains (incl. authenticated rami_levy)
    compact_out = _serialize_basket_resolution(res, compact=True)
    full_out = _serialize_basket_resolution(res, compact=False)
    assert compact_out["compact"] is True
    assert len(compact_out["chain_summaries"]) == 4
    assert "rami_levy" in compact_out["detail_chains"]
    assert "shufersal" in compact_out["detail_chains"]
    assert len(compact_out["detail_chains"]) == 3
    assert "tiv_taam" not in compact_out["detail_chains"]
    # Verify compact JSON is materially smaller than full JSON
    assert len(json.dumps(compact_out, ensure_ascii=False)) < len(json.dumps(full_out, ensure_ascii=False))


@pytest.mark.asyncio
async def test_grocery_search_accepts_singular_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    """Passing chain='rami_levy' (singular) must restrict search_all to ['rami_levy']."""
    captured: dict[str, object] = {}

    async def _fake_search_all(*, query, chains, barcode, preferred_brand, limit, trace_id):
        captured["chains"] = chains
        return {"rami_levy": []}

    from groceries_mcp import server
    monkeypatch.setattr(server._registry, "search_all", _fake_search_all)
    res = await grocery_search(query="בננה", chain="rami_levy")
    assert captured["chains"] == ["rami_levy"]
    assert list(res["results"].keys()) == ["rami_levy"]


@pytest.mark.asyncio
async def test_basket_complete_chain_always_beats_cheaper_4_of_5_chain(tmp_path: Path) -> None:
    """In regular basket comparison, a 5/5 chain must ALWAYS beat a cheaper 4/5 (80%) chain,
    and an exact-brand miss must surface a substitute on ResolvedItem.substitutes."""
    mem = GroceryMemory(tmp_path / "mem2.db")
    reg = ProviderRegistry(max_concurrency=4)

    def _pm(chain: ChainId, sku: str, name: str, price: float, score: float = 95.0) -> ProductMatch:
        return ProductMatch(
            chain=chain,
            sku=sku,
            name=name,
            price_nis=price,
            unit_price_nis=price,
            unit_price_base="unit",
            pack_size_base=1.0,
            match_score=score,
            product_url=f"https://example.com/{chain.value}/{sku}",
        )

    # Rami Levy has 4/5 items much cheaper, misses exact "קוטג' תנובה 5%" but has generic "קוטג' 5%" (טרה)
    reg.register(_StubProvider(ChainId.RAMI_LEVY, "רמי לוי", {
        "חלב 3%": [_pm(ChainId.RAMI_LEVY, "1", "חלב 3%", 5.0)],
        "לחם אחיד": [_pm(ChainId.RAMI_LEVY, "2", "לחם אחיד", 6.0)],
        "ביצים L": [_pm(ChainId.RAMI_LEVY, "3", "ביצים L", 11.0)],
        "גבינה צהובה": [_pm(ChainId.RAMI_LEVY, "4", "גבינה צהובה", 15.0)],
        "קוטג' 5%": [_pm(ChainId.RAMI_LEVY, "5sub", "קוטג' טרה 5%", 5.8, score=80.0)],
    }))
    # Shufersal has all 5/5 items slightly more expensive
    reg.register(_StubProvider(ChainId.SHUFERSAL, "שופרסל", {
        "חלב 3%": [_pm(ChainId.SHUFERSAL, "10", "חלב 3%", 7.0)],
        "לחם אחיד": [_pm(ChainId.SHUFERSAL, "20", "לחם אחיד", 8.0)],
        "ביצים L": [_pm(ChainId.SHUFERSAL, "30", "ביצים L", 14.0)],
        "גבינה צהובה": [_pm(ChainId.SHUFERSAL, "40", "גבינה צהובה", 20.0)],
        "קוטג' תנובה 5%": [_pm(ChainId.SHUFERSAL, "50", "קוטג' תנובה 5%", 6.9)],
    }))

    items = [
        {"query": "חלב 3%"},
        {"query": "לחם אחיד"},
        {"query": "ביצים L"},
        {"query": "גבינה צהובה"},
        {"query": "קוטג' תנובה 5%", "generic_query": "קוטג' 5%", "brand": "תנובה"},
    ]
    res = await reg.resolve_basket(items, memory=mem, use_memory=False, allow_private_label=False, channel="in_store")
    assert res.cheapest_apples_to_apples_chain == "shufersal"
    assert res.chain_summaries[0].chain == ChainId.SHUFERSAL
    assert res.chain_summaries[0].is_complete is True
    assert res.chain_summaries[1].chain == ChainId.RAMI_LEVY
    assert res.chain_summaries[1].missing_count == 1
    assert res.chain_summaries[1].substitute_count == 1

    cottage = next(it for it in res.items if "קוטג" in it.query)
    assert "rami_levy" in cottage.missing_chains
    assert "rami_levy" in cottage.substitutes
    assert cottage.substitutes["rami_levy"].name == "קוטג' טרה 5%"
