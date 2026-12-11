"""Unit tests for fresh produce splitting, delivery policies, and produce chain adapters."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from groceries_mcp.adapters.base import (
    GroceryProvider,
    classify_basket_items,
    is_fresh_produce_query,
)
from groceries_mcp.adapters.noy_hasade import NoyHasadeProvider
from groceries_mcp.adapters.registry import ProviderRegistry
from groceries_mcp.adapters.rexail import AdonLeonProvider, FreshukProvider
from groceries_mcp.adapters.woo_produce import (
    CarmellaProvider,
    MeshekMellerProvider,
    ShookitProvider,
    TzahileProvider,
    _scale_woo_price,
)
from groceries_mcp.config import GroceriesConfig
from groceries_mcp.models import (
    CartFillResult,
    CartItemRequest,
    ChainCapabilities,
    ChainCategory,
    ChainId,
    ChainStatus,
    ProductMatch,
)
from groceries_mcp.preferences import GroceryMemory
from groceries_mcp.security import SessionStore


def _make_cfg(tmp_path: Path) -> GroceriesConfig:
    return GroceriesConfig(
        state_dir=tmp_path,
        sessions_dir=tmp_path / "sessions",
        logs_dir=tmp_path / "logs",
        db_path=tmp_path / "groceries.db",
        food_mcp_sessions_dir=tmp_path / "food_sessions",
    )


def test_fresh_produce_classification_accuracy() -> None:
    produce_cases = [
        "עגבניות",
        "עגבניות שרי",
        "מלפפונים",
        "בננות",
        "אבוקדו",
        "בצל יבש",
        "בצל סגול",
        "גמבה",
        "תפוחי אדמה",
        "בטטה",
        "ברוקולי",
        "כוסברה",
        "פטרוזיליה",
        "נענע",
        "בזיליקום",
        "פטריות שמפיניון",
        "תותים",
        "ענבים ירוקים",
        "תמרים לחים",
        "לימונים",
        "ג'ינג'ר",
    ]
    for item in produce_cases:
        assert is_fresh_produce_query(item), f"Expected produce=True for {item!r}"

    supermarket_cases = [
        "חלב 3%",
        "קוטג' תנובה 5%",
        "גבינה צהובה עמק",
        "טחינה - הר הברכה",
        "רסק עגבניות",
        "רוטב עגבניות",
        "שמן זית",
        "מלפפון חמוץ",
        "מיץ לימון",
        "מיץ תפוזים",
        "חטיף תמרים",
        "תמרים יבשים",
        "תמרים",
        "פלפל שחור",
        "שום כתוש",
        "אבקת שום",
        "ברוקולי קפוא",
        "תפוצ'יפס",
        "יוגורט תות",
        "דניאלה תות בננה",
        "נייר טואלט לילי",
    ]
    for item in supermarket_cases:
        assert not is_fresh_produce_query(item), f"Expected produce=False for {item!r}"


def test_classify_basket_items_preserves_quantities() -> None:
    raw = [
        "חלב 3% x2",
        "1.5 קילו עגבניות",
        "רסק עגבניות x3",
        "כוסברה",
        "פטריות שמפיניון",
        "מלפפונים",
        "שמן זית",
        "בננות",
    ]
    super_items, prod_items = classify_basket_items(raw)
    assert super_items == ["חלב 3% x2", "רסק עגבניות x3", "שמן זית"]
    assert prod_items == ["1.5 קילו עגבניות", "כוסברה", "פטריות שמפיניון", "מלפפונים", "בננות"]


def test_woo_price_scaling_and_variable_weight_range(tmp_path: Path) -> None:
    assert _scale_woo_price("1390", 2) == 13.9
    assert _scale_woo_price(29.9, 2) == 29.9
    assert _scale_woo_price("2590", 2) == 25.9

    cfg = _make_cfg(tmp_path)
    sessions = SessionStore(cfg.sessions_dir)
    provider = MeshekMellerProvider(cfg, sessions)

    # Meshek Meller cucumber: 1.53 NIS per piece, 13.90 NIS per kg
    item = {
        "id": 46753,
        "name": "מלפפון מובחר",
        "sku": "34931",
        "prices": {
            "price": "153",
            "currency_minor_unit": 2,
            "price_range": {"min_amount": "153", "max_amount": "1390"},
        },
        "is_in_stock": True,
        "permalink": "https://meshekmeller.co.il/product/cucumber/",
    }
    match = provider._woo_item_to_match(item, query="מלפפונים")
    assert match is not None
    assert match.price_nis == 13.9
    assert match.selling_method == "weight"
    assert match.unit_price_base == "100g"
    assert match.unit_price_nis == 1.39


def test_noy_hasade_product_conversion(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    sessions = SessionStore(cfg.sessions_dir)
    provider = NoyHasadeProvider(cfg, sessions)

    item = {
        "id": 571,
        "sku": "2",
        "name": "מלפפון",
        "weight": "0.145",
        "price": "13.9",
        "sale_price": None,
        "pricingType": "both",
        "slug": "cucumber",
        "stockStatus": True,
        "isPer100Gr": False,
        "isPack": False,
    }
    match = provider._product_to_match(item, query="מלפפונים")
    assert match is not None
    assert match.price_nis == 13.9
    assert match.selling_method == "weight"
    assert match.unit_price_nis == 1.39
    assert match.product_url == "https://noyhasade.co.il/product/cucumber"


def test_rexail_product_conversion(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    sessions = SessionStore(cfg.sessions_dir)
    provider = AdonLeonProvider(cfg, sessions)
    assert "adonleonkatz" in provider._base_url

    item = {
        "id": 9991,
        "obfuscatedId": "abc123",
        "fullName": "עגבניה חממה",
        "price": 9.9,
        "soldByWeight": True,
        "activeForOnline": True,
    }
    match = provider._product_to_match(item, query="עגבניות")
    assert match is not None
    assert match.price_nis == 9.9
    assert match.selling_method == "weight"
    assert match.unit_price_nis == 0.99
    assert match.product_url == "https://www.adonleonkatz.co.il/product-details/abc123"


class _StubProvider(GroceryProvider):
    def __init__(
        self,
        chain_id: ChainId,
        display_name: str,
        category: ChainCategory,
        catalog: dict[str, tuple[str, float, str]],
    ) -> None:
        self.chain_id = chain_id
        self.display_name = display_name
        self.category = category
        self.capabilities = ChainCapabilities()
        self._catalog = catalog

    async def status(self) -> ChainStatus:
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            category=self.category,
            authenticated=False,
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
        for k, (name, price, sm) in self._catalog.items():
            if k in query:
                return [
                    ProductMatch(
                        chain=self.chain_id,
                        sku=f"{self.chain_id.value}-{k}",
                        name=name,
                        price_nis=price,
                        unit_price_nis=round(price / 10.0, 2) if sm == "weight" else price,
                        unit_price_base="100g" if sm == "weight" else "unit",
                        pack_size_base=1000.0 if sm == "weight" else 1.0,
                        selling_method=sm,
                        match_score=98.0,
                    )
                ]
        return []

    async def fill_cart(self, items: list[CartItemRequest], *, mode: str = "replace") -> CartFillResult:
        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="browser_handoff",
            synced_to_store=False,
            checkout_url="https://example.com/checkout",
            cart_url="https://example.com/cart",
        )


@pytest.mark.asyncio
async def test_resolve_split_basket_and_min_order_fold_suggestion(tmp_path: Path) -> None:
    memory = GroceryMemory(tmp_path / "groceries.db")
    reg = ProviderRegistry()
    reg.register(
        _StubProvider(
            ChainId.RAMI_LEVY,
            "רמי לוי",
            ChainCategory.SUPERMARKET,
            {"חלב": ("חלב 3%", 7.2, "unit"), "רסק": ("רסק עגבניות", 4.5, "unit")},
        )
    )
    reg.register(
        _StubProvider(
            ChainId.FRESHUK,
            "פרשוק",
            ChainCategory.PRODUCE,
            {"עגבני": ("עגבניה", 9.9, "weight"), "כוסברה": ("כוסברה צרור", 4.9, "unit")},
        )
    )
    reg.register(
        _StubProvider(
            ChainId.NOY_HASADE,
            "נוי השדה",
            ChainCategory.PRODUCE,
            {"עגבני": ("עגבניה", 11.9, "weight"), "כוסברה": ("כוסברה", 5.9, "unit")},
        )
    )

    split = await reg.resolve_split_basket(
        ["חלב 3%", "רסק עגבניות", "עגבניות", "כוסברה"],
        memory=memory,
    )
    assert split.split_produce is True
    assert split.supermarket_items == ["חלב 3%", "רסק עגבניות"]
    assert split.produce_items == ["עגבניות", "כוסברה"]
    assert split.supermarket_basket is not None
    assert split.produce_basket is not None
    assert [s.chain for s in split.supermarket_basket.chain_summaries] == [ChainId.RAMI_LEVY]
    assert {s.chain for s in split.produce_basket.chain_summaries} == {ChainId.FRESHUK, ChainId.NOY_HASADE}
    assert split.produce_basket.cheapest_apples_to_apples_chain == "freshuk"
    # Small 14.8 NIS produce basket is below both Freshuk (150 NIS) and Noy HaSade (180 NIS) minimums
    assert split.produce_below_min_order is True
    assert split.fold_suggestion is not None
    assert "split_produce=False" in split.fold_suggestion
