"""Unit tests for Shufersal HTML cart parsing, unit-price/matching accuracy fixes,
compact SuperMCP comparison, and 1-shot cart auditing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from groceries_mcp.adapters.base import (
    GroceryProvider,
    compute_unit_price,
    is_store_private_label_barcode,
    score_product_match,
)
from groceries_mcp.adapters.registry import ProviderRegistry
from groceries_mcp.adapters.shufersal import parse_shufersal_cart_html
from groceries_mcp.models import (
    CartFillResult,
    CartItemRequest,
    ChainCapabilities,
    ChainId,
    ChainStatus,
    ProductMatch,
)
from groceries_mcp.preferences import GroceryMemory
from groceries_mcp.supermcp_client import SuperMcpClient


SAMPLE_POPULATED_SHUFERSAL_HTML = """
<section id="cartMiddleContent">
  <article class="miglog-prod miglog-sellingmethod-by_unit" data-product-code="P_7290111346538" data-entry-qty="4.0">
    <h3 class="miglog-text3 miglog-prod-name ">
      <a title="האגיס פרידום דריי מידה+5" data-product-code="P_7290111346538">האגיס פרידום דריי מידה+5</a>
    </h3>
    <h3 class="miglog-text3 miglog-bold miglog-notInStock-msg">חסר במלאי</h3>
    <span class="miglog-text2 miglog-prod-totalPrize ">167.60₪שקלים חדשים</span>
    <span class="miglog-text3 miglog-prod-totalDiscount">₪שקלים חדשים -67.60</span>
  </article>
  <article class="miglog-prod miglog-sellingmethod-by_unit" data-product-code="P_7296073749622" data-entry-qty="1.0">
    <h3 class="miglog-text3 miglog-prod-name ">
      <a title="קקאו" data-product-code="P_7296073749622">קקאו</a>
    </h3>
    <span class="miglog-text2 miglog-prod-totalPrize ">9.90₪שקלים חדשים</span>
  </article>
</section>
<footer>
  <span class="miglog-cart-summary-itemnum">2</span>
  <span class="totalPrice miglog-cart-summary-visible-only miglog-cart-summary-totalprice">
    145.80<span class="number miglog-text3">₪</span>
  </span>
  <span class="discountCartBottom"><span>₪</span>67.60</span>
</footer>
"""

SAMPLE_EXPIRED_SHUFERSAL_HTML = """
<section class="timeSlotMiniCart notShippingInfo"></section>
<section class="miglog-cart-noprod text-center "><h3>שנתחיל לקנות?</h3></section>
<span class="totalPrice miglog-cart-summary-visible-only miglog-cart-summary-totalprice">0.00<span>₪</span></span>
"""


def test_parse_shufersal_cart_html_populated_and_discounts() -> None:
    parsed = parse_shufersal_cart_html(SAMPLE_POPULATED_SHUFERSAL_HTML)
    assert parsed["session_likely_expired"] is False
    assert parsed["item_count"] == 2
    assert parsed["official_total_with_delivery_nis"] == 145.80
    assert parsed["total_savings_nis"] == 67.60
    assert parsed["goods_gross_nis"] == 177.50
    assert parsed["goods_net_nis"] == 109.90
    assert parsed["inferred_delivery_fee_nis"] == 35.90

    huggies = parsed["items"][0]
    assert huggies["sku"] == "P_7290111346538"
    assert huggies["barcode"] == "7290111346538"
    assert huggies.get("is_private_label") is None
    assert huggies["quantity"] == 4.0
    assert huggies["gross_total_nis"] == 167.60
    assert huggies["discount_nis"] == 67.60
    assert huggies["net_total_nis"] == 100.00
    assert huggies["net_unit_price_nis"] == 25.00

    cocoa = parsed["items"][1]
    assert cocoa["barcode"] == "7296073749622"
    assert cocoa["is_private_label"] is True
    assert cocoa["net_total_nis"] == 9.90


def test_parse_shufersal_cart_html_expired_session() -> None:
    parsed = parse_shufersal_cart_html(SAMPLE_EXPIRED_SHUFERSAL_HTML)
    assert parsed["item_count"] == 0
    assert parsed["session_likely_expired"] is True


def test_private_label_barcode_detection() -> None:
    assert is_store_private_label_barcode("7296073749622") == "shufersal"
    assert is_store_private_label_barcode("7296073219347") == "shufersal"
    assert is_store_private_label_barcode("7290111346538") is None
    assert is_store_private_label_barcode("8715700110141") is None


def test_compute_unit_price_guards_wholesaler_case_pack() -> None:
    # Rami Levy "פיטנס קרקר דק סלק 16*140גרם" sold for 8.40 NIS is a SINGLE 140g box (not 2240g!)
    up, base, pack, _ = compute_unit_price(
        8.40,
        name="פיטנס קרקר דק סלק 16*140גרם",
        weight_value="140",
        weight_uom="גרם",
    )
    assert base == "100g"
    assert pack == 140.0
    assert up == 6.0

    # Real consumer multipack (e.g. 5*30g bars for 12.10 NIS -> 2.42 NIS/bar) still multiplies
    up2, base2, pack2, _ = compute_unit_price(
        12.10,
        name="קורנפלקס אלופים 5*30 גרם",
        weight_value="30",
        weight_uom="גרם",
    )
    assert base2 == "100g"
    assert pack2 == 150.0
    assert up2 == round(12.10 / 1.5, 2)


def test_score_product_match_rejects_category_mismatches() -> None:
    # Butter must NEVER match raw chicken breast ("מהדרין" modifier trap)
    assert score_product_match("חמאה מהדרין", "חזה עוף טרי ארוז מהדרין") < 40.0
    assert score_product_match("חמאה מהדרין", "כוסברה מהדרין רמי לוי") < 40.0
    # Cocoa powder must NEVER match Bahlsen Hit biscuits or Nutella spread
    assert score_product_match("קקאו", "בלזן היט קקאו 220גרם") < 40.0
    assert score_product_match("קקאו", "ממרח אגוזי לוז עם קקאו נוטלה 750 גרם") < 40.0
    # Date snack must NEVER match plain peanut butter jar
    assert score_product_match("חטיף תמר מילוי חמאת קוקוס", "חמאת בוטנים רמילוי") < 40.0
    assert score_product_match("חטיף תמר חמאת בוטנים", "חמאת בוטנים רמילוי") < 40.0
    # Spread in jar must NEVER match chocolate lentils in jar
    assert score_product_match("ממרח בצנצנת", "עדשי שוקולד בצנצנת 180גר") < 40.0
    # Real matches still score high!
    assert score_product_match("חמאה מהדרין", "חמאה תנובה מהדרין 200 גרם") >= 70.0
    assert score_product_match("אבקת קקאו", "אבקת קקאו 150 גרם") >= 75.0


@pytest.mark.asyncio
async def test_compare_basket_compact_enforces_gtin_xor_query_and_strips_private_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = SuperMcpClient()
    captured: list[dict[str, Any]] = []

    async def _fake_call(
        tool_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str | None = None,
        timeout_seconds: float | None = None,
        max_attempts: int = 2,
    ) -> dict[str, Any]:
        captured.append(arguments)
        return {
            "plans": [
                {
                    "serviceSlug": "shufersal-online",
                    "chainId": "7290027600007",
                    "brand": "שופרסל ONLINE",
                    "pricedLines": 2,
                    "requestedLines": 2,
                    "itemsSubtotal": 109.9,
                    "itemsComparableSubtotal": 109.9,
                    "assumedDeliveryFee": 35.9,
                    "deliveredComparableTotal": 145.8,
                    "meetsMinimum": True,
                    "lines": [
                        {
                            "name": "חיתולי האגיס 5+",
                            "qty": 4,
                            "unitPrice": 41.9,
                            "lineTotal": 100.0,
                            "promoApplied": True,
                            "promoDescription": "4ב100 האגיס",
                        }
                    ],
                    "missingItems": [],
                    "handoffUrl": "https://supermcp.co.il/b#abc",
                },
                {
                    "serviceSlug": "wolt-victory-allenby",
                    "chainId": "7290696200003",
                    "brand": "ויקטורי אלנבי",
                    "pricedLines": 1,
                    "requestedLines": 2,
                    "itemsSubtotal": 50.0,
                    "itemsComparableSubtotal": 150.0,
                    "deliveryFee": 10.0,
                    "deliveredComparableTotal": 160.0,
                    "lines": [],
                    "missingItems": [],
                },
                {
                    "serviceSlug": "wolt-victory-rothschild",
                    "chainId": "7290696200003",
                    "brand": "ויקטורי רוטשילד",
                    "pricedLines": 1,
                    "requestedLines": 2,
                    "itemsSubtotal": 52.0,
                    "itemsComparableSubtotal": 152.0,
                    "deliveryFee": 10.0,
                    "deliveredComparableTotal": 162.0,
                    "lines": [],
                    "missingItems": [],
                },
            ]
        }

    monkeypatch.setattr(client, "call_tool", _fake_call)
    res = await client.compare_basket_compact(
        [
            {"name": "האגיס 5+", "barcode": "7290111346538", "quantity": 4},
            {"name": "קקאו", "barcode": "7296073749622", "quantity": 1},  # Shufersal private label!
        ],
        city="Givatayim",
    )
    assert res["ok"] is True
    sent_items = captured[0]["items"]
    # Strict gtin XOR query!
    assert sent_items[0] == {"gtin": "7290111346538", "pack_qty": 4}
    assert sent_items[1] == {"query": "קקאו"}  # private-label barcode stripped to Hebrew query!
    # Duplicate Wolt Victory branch deduplicated
    assert len(res["plans"]) == 2
    assert res["plans"][0]["promo_savings_nis"] == 67.6
    assert res["plans"][0]["canonical_chain"] == "shufersal"


class _StubProvider(GroceryProvider):
    def __init__(self, cid: ChainId, name: str, catalog: dict[str, ProductMatch]) -> None:
        self.chain_id = cid
        self.display_name = name
        self.capabilities = ChainCapabilities()
        self._catalog = catalog

    async def status(self) -> ChainStatus:
        return ChainStatus(chain=self.chain_id, display_name=self.display_name, authenticated=True, capabilities=self.capabilities)

    async def search_products(
        self,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        if barcode and barcode in self._catalog:
            return [self._catalog[barcode]]
        for k, v in self._catalog.items():
            if k in query or query in v.name:
                return [v]
        return []

    async def fill_cart(self, items: list[CartItemRequest], *, mode: str = "replace") -> CartFillResult:
        raise NotImplementedError


@pytest.mark.asyncio
async def test_registry_structured_barcode_and_cheapest_unit_price_ranking(tmp_path: Path) -> None:
    mem = GroceryMemory(tmp_path / "g.db")
    reg = ProviderRegistry()
    reg.register(
        _StubProvider(
            ChainId.SHUFERSAL,
            "שופרסל",
            {
                "7290111346538": ProductMatch(
                    chain=ChainId.SHUFERSAL, sku="P_7290111346538", name="האגיס 5+",
                    price_nis=41.9, barcode="7290111346538", unit_price_nis=1.55,
                    unit_price_base="unit", pack_size_base=27.0, match_score=100.0,
                ),
                "7296073749622": ProductMatch(
                    chain=ChainId.SHUFERSAL, sku="P_7296073749622", name="קקאו MONRO",
                    price_nis=9.9, barcode="7296073749622", unit_price_nis=6.6,
                    unit_price_base="100g", pack_size_base=150.0, match_score=100.0,
                ),
            },
        )
    )
    reg.register(
        _StubProvider(
            ChainId.RAMI_LEVY,
            "רמי לוי",
            {
                "7290111346538": ProductMatch(
                    chain=ChainId.RAMI_LEVY, sku="404346", name="האגיס 5+",
                    price_nis=25.5, barcode="7290111346538", unit_price_nis=0.94,
                    unit_price_base="unit", pack_size_base=27.0, match_score=100.0,
                ),
                # Rami Levy does NOT have Shufersal's 7296073749622 barcode, only generic cocoa!
                "אבקת קקאו": ProductMatch(
                    chain=ChainId.RAMI_LEVY, sku="465502", name="אבקת קקאו 150 גרם",
                    price_nis=8.5, barcode="7290106772120", unit_price_nis=5.67,
                    unit_price_base="100g", pack_size_base=150.0, match_score=90.0,
                ),
            },
        )
    )

    res = await reg.resolve_basket(
        [
            {"query": "האגיס 5+", "barcode": "7290111346538", "quantity": 4},
            {"query": "אבקת קקאו", "barcode": "7296073749622", "quantity": 1},
        ],
        memory=mem,
        apply_discounts=False,
    )
    # Rami Levy matched BOTH: exact barcode for Huggies AND brand-agnostic query for Shufersal's private-label cocoa!
    assert res.cheapest_unit_price_chain == "rami_levy"
    rl_sum = next(s for s in res.chain_summaries if s.chain == ChainId.RAMI_LEVY)
    assert rl_sum.matched_count == 2
    assert rl_sum.estimated_subtotal_nis == round(25.5 * 4 + 8.5, 2)


def test_private_label_shorter_titles_reach_tier1() -> None:
    assert score_product_match("חלב בקרטון 3% שומן", "חלב טרי 3% 1 ליטר רמי לוי") >= 70.0
    assert score_product_match("משקה סויה ללא תוספת סוכר", "משקה סויה ללא סוכר רמי לוי 1 ליטר") >= 70.0
    assert score_product_match("נוזל כלים ניחוח לימון", "נוזל כלים לימון 1.6 רמילוי") >= 70.0
    assert score_product_match("סילאן בקבוק לחיץ", "סילאן לחיץ 360 גרם רמי לוי") >= 70.0
    assert score_product_match("אבקת קקאו", "קקאו 150ג השף") >= 70.0


@pytest.mark.asyncio
async def test_allow_private_label_prefers_cheaper_store_brand_when_unbranded(tmp_path: Path) -> None:
    mem = GroceryMemory(tmp_path / "g2.db")
    reg = ProviderRegistry()
    # Rami Levy has BOTH cheaper private-label dish soap AND pricier exact-barcode Fairy, plus exact Heinz spread
    rl_provider = _StubProvider(
        ChainId.RAMI_LEVY,
        "רמי לוי",
        {
            "4084500088917": ProductMatch(
                chain=ChainId.RAMI_LEVY, sku="341864", name="נוזל כלים פיירי לימון 900 מל",
                price_nis=12.8, barcode="4084500088917", unit_price_nis=1.42,
                unit_price_base="100ml", pack_size_base=900.0, match_score=100.0,
            ),
            "נוזל כלים": ProductMatch(
                chain=ChainId.RAMI_LEVY, sku="337127", name="נוזל כלים לימון 1.6 רמילוי",
                price_nis=11.9, barcode="7290106543210", unit_price_nis=0.74,
                unit_price_base="100ml", pack_size_base=1600.0, match_score=85.0,
            ),
            "8715700110141": ProductMatch(
                chain=ChainId.RAMI_LEVY, sku="335435", name="ממרח היינץ צנצנת 460 גר",
                price_nis=9.8, barcode="8715700110141", unit_price_nis=2.13,
                unit_price_base="100g", pack_size_base=460.0, match_score=100.0,
            ),
        },
    )
    reg.register(rl_provider)

    res = await reg.resolve_basket(
        [
            {"query": "נוזל כלים ניחוח לימון", "barcode": "4084500088917", "quantity": 1},
            {"query": "ממרח בצנצנת", "barcode": "8715700110141", "quantity": 1},
        ],
        memory=mem,
        apply_discounts=False,
        allow_private_label=True,
    )
    # 1) Unbranded dish soap picks cheaper Rami Levy private label (11.90 NIS / 1.6L) instead of locking to Fairy barcode!
    dish_match = res.items[0].matches["rami_levy"]
    assert dish_match.sku == "337127"
    assert dish_match.price_nis == 11.9
    # 2) Vague title "ממרח בצנצנת" has no query match -> rescued cleanly by exact Heinz barcode!
    spread_match = res.items[1].matches["rami_levy"]
    assert spread_match.sku == "335435"
    assert spread_match.price_nis == 9.8


@pytest.mark.asyncio
async def test_supermcp_allow_private_label_sends_query_for_unbranded_gtin(monkeypatch: pytest.MonkeyPatch) -> None:
    client = SuperMcpClient()
    captured: list[dict[str, Any]] = []

    async def _fake_call(
        tool_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str | None = None,
        timeout_seconds: float | None = None,
        max_attempts: int = 2,
    ) -> dict[str, Any]:
        captured.append(arguments)
        return {"plans": []}

    monkeypatch.setattr(client, "call_tool", _fake_call)
    await client.compare_basket_compact(
        [
            {"query": "האגיס 5+", "barcode": "7290111346538", "quantity": 4},  # Branded -> GTIN
            {"query": "נוזל כלים ניחוח לימון", "barcode": "4084500088917", "quantity": 1},  # Unbranded -> query!
            {"query": "ממרח בצנצנת", "barcode": "8715700110141", "quantity": 1},  # Vague title -> GTIN!
        ],
        allow_private_label=True,
    )
    sent = captured[0]["items"]
    assert sent[0] == {"gtin": "7290111346538", "pack_qty": 4}
    assert sent[1] == {"query": "נוזל כלים ניחוח לימון"}
    assert sent[2] == {"gtin": "8715700110141"}


class _MultiHitProvider(GroceryProvider):
    def __init__(self, cid: ChainId, name: str, hits_by_query: dict[str, list[ProductMatch]]) -> None:
        self.chain_id = cid
        self.display_name = name
        self.capabilities = ChainCapabilities()
        self._hits = hits_by_query

    async def status(self) -> ChainStatus:
        return ChainStatus(chain=self.chain_id, display_name=self.display_name, authenticated=True, capabilities=self.capabilities)

    async def search_products(
        self,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        return list(self._hits.get(query, []))[:limit]

    async def fill_cart(self, items: list[CartItemRequest], *, mode: str = "replace") -> CartFillResult:
        raise NotImplementedError


@pytest.mark.asyncio
async def test_compact_serialization_surfaces_alts_and_rejected_candidates_for_llm_judge(tmp_path: Path) -> None:
    from groceries_mcp.server import _serialize_basket_resolution

    mem = GroceryMemory(tmp_path / "g3.db")
    reg = ProviderRegistry()
    # Register 3 chains so compact serialization activates (> 2 chains)
    reg.register(
        _MultiHitProvider(
            ChainId.RAMI_LEVY,
            "רמי לוי",
            {
                "אבקת קקאו": [
                    ProductMatch(chain=ChainId.RAMI_LEVY, sku="421039", name="אבקת קקאו מיה 300ג", price_nis=21.0, match_score=80.0),
                    ProductMatch(chain=ChainId.RAMI_LEVY, sku="474259", name="קקאו 150ג השף", price_nis=11.7, match_score=74.0),
                ],
                "מוצר נדיר": [
                    ProductMatch(chain=ChainId.RAMI_LEVY, sku="999", name="מוצר דומה באמת", price_nis=12.0, match_score=32.0),
                ],
            },
        )
    )
    reg.register(_MultiHitProvider(ChainId.SHUFERSAL, "שופרסל", {}))
    reg.register(_MultiHitProvider(ChainId.TIV_TAAM, "טיב טעם", {}))

    res = await reg.resolve_basket(["אבקת קקאו", "מוצר נדיר"], memory=mem, apply_discounts=False)
    ser = _serialize_basket_resolution(res, compact=True)

    # Non-exact match (< 85) exposes `alts` so the LLM judge can pick "קקאו 150ג השף" (11.7 NIS) directly
    cocoa_match = ser["items"][0]["matches"]["rami_levy"]
    assert cocoa_match["sku"] == "421039"
    assert len(cocoa_match["alts"]) == 1
    assert cocoa_match["alts"][0]["sku"] == "474259"

    # Rejected candidate (< 40 but >= 20) is surfaced under `rejected_candidates` so the LLM judge can rescue novel edge cases!
    rare_item = ser["items"][1]
    assert "rami_levy" in rare_item["missing_in_top"]
    assert rare_item["rejected_candidates"]["rami_levy"][0]["sku"] == "999"


def test_shufersal_short_sku_expansion_barcodes_equal_and_undelivered_html() -> None:
    from groceries_mcp.adapters.base import barcodes_equal, infer_barcode_from_shufersal_sku

    # Short Shufersal P_<5..7 digits> codes expand to valid Israeli GS1 EAN-13
    assert infer_barcode_from_shufersal_sku("P_523224") == "7290000523224"
    assert infer_barcode_from_shufersal_sku("P_4122270") == "7290004122270"
    assert infer_barcode_from_shufersal_sku("P_104799") == "7290000104799"
    # Invalid check digit or weighted item must NOT expand
    assert infer_barcode_from_shufersal_sku("P_523225") is None
    assert infer_barcode_from_shufersal_sku("P_523224", selling_method="weight") is None
    # Leading-zero UPC-A / EAN-13 equality
    assert barcodes_equal("36000516876", "036000516876") is True
    assert barcodes_equal("036000516876", "0036000516876") is True

    # Undelivered cart HTML (no slot chosen -> diff == 0.0, no "כולל דמי משלוח") must NOT claim 0 NIS delivery,
    # AND miglog-prod-totalDiscount must NOT hijack cart totalDiscount!
    undelivered_html = """
    <section class="timeSlotMiniCart notShippingInfo"></section>
    <article class="miglog-prod miglog-sellingmethod-by_unit" data-product-code="P_523224" data-entry-qty="2.0">
      <h3 class="miglog-prod-name"><a title="מלח ים דק" data-product-code="P_523224">מלח ים דק</a></h3>
      <span class="miglog-prod-totalPrize">17.80₪</span>
      <span class="miglog-prod-totalDiscount">-2.00₪</span>
    </article>
    <article class="miglog-prod miglog-sellingmethod-by_unit" data-product-code="P_104799" data-entry-qty="1.0">
      <h3 class="miglog-prod-name"><a title="שעועית לבנה מבושלת" data-product-code="P_104799">שעועית לבנה מבושלת</a></h3>
      <span class="miglog-prod-totalPrize">21.90₪</span>
      <span class="miglog-prod-totalDiscount">-3.00₪</span>
    </article>
    <span class="miglog-cart-summary-totalprice">34.70<span>₪</span></span>
    <span class="totalDiscount">סה"כ חסכת: ₪5.00</span>
    """
    parsed = parse_shufersal_cart_html(undelivered_html)
    assert parsed["session_likely_expired"] is False
    assert parsed["items"][0]["barcode"] == "7290000523224"
    assert parsed["items"][1]["barcode"] == "7290000104799"
    assert parsed["total_savings_nis"] == 5.0
    assert parsed["inferred_delivery_fee_nis"] is None
    assert parsed["official_total_with_delivery_nis"] is None
    assert parsed["cart_summary_total_nis"] == 34.70


def test_scoring_brand_locks_secondary_prepositions_sizes_and_generic_tokens() -> None:
    from groceries_mcp.adapters.base import is_underspecified_cart_title

    # 1. preferred_brand must NOT floor unrelated products or wrong flavors to 62
    assert score_product_match("חמאה תנובה", "חלב תנובה 3% 1 ליטר", preferred_brand="תנובה") < 40.0
    assert score_product_match("אקטימל לבן מארז", "אקטימל שמינייה תות", preferred_brand="אקטימל") < 60.0
    # Absent preferred_brand caps < 40 (never auto-accepted as match)
    assert score_product_match("טחינה", "טחינה גולמית רמי לוי 500 גרם", preferred_brand="הר ברכה") < 40.0
    assert score_product_match("גבינה צהובה טל העמק 32%", "גבינה צהובה אצבעות עמק 28% 172 גרם", preferred_brand="טל העמק") < 40.0

    # 2. Secondary-ingredient prepositions must NOT enter Tier 1 (>= 70)
    assert score_product_match("דבש", "חרדל דיז'ון עם דבש 500 גרם") < 65.0
    assert score_product_match("טחינה", "סלט חומוס עם טחינה 1 ק\"ג") < 65.0
    assert score_product_match("יוגורט יווני", "עוגיות במילוי קרם יוגורט יווני 400 גרם") < 65.0

    # 3. Critical tokens ("אבקת", "גולמית") and size/stage digits ("מידה 4", "שלב 1") must be enforced
    assert score_product_match("אבקת סוכר", "סוכר לבן 1 ק\"ג") < 65.0
    assert score_product_match("אבקת כביסה", "מרכך כביסה 4 ליטר") < 65.0
    assert score_product_match("טחינה גולמית", "סלט טחינה 500 גרם") < 65.0
    assert score_product_match("האגיס פרידום דריי מידה 4", "חיתולי האגיס פרידום דריי שלב 2 44 יח") < 65.0
    assert score_product_match("האגיס פרידום דריי מידה 4", "חיתולי האגיס פרידום דריי שלב 4 30 יח") >= 70.0
    assert score_product_match("מטרנה שלב 1", "מטרנה שלב 3 700 גרם") < 65.0
    assert score_product_match("מטרנה שלב 1", "מטרנה שלב 1 700 גרם") >= 70.0

    # 4. General underspecified cart title detector (not limited to 3 hardcoded spread strings)
    assert is_underspecified_cart_title("ממרח בצנצנת") is True
    assert is_underspecified_cart_title("ממרח לחיץ") is True
    assert is_underspecified_cart_title("רוטב בבקבוק") is True
    assert is_underspecified_cart_title("חטיף במארז") is True
    assert is_underspecified_cart_title("נוזל כלים ניחוח לימון") is False
    assert is_underspecified_cart_title("קקאו") is False
    assert is_underspecified_cart_title("חלב בקרטון 3% שומן") is False


def test_memory_lookup_preferred_brand_prefix_and_online_voucher_filter(tmp_path: Path) -> None:
    import time
    from groceries_mcp.discounts import DiscountCache

    mem = GroceryMemory(tmp_path / "pref.db")
    mem.save_item("גבינה צהובה", preferred_brand="עמק")
    mem.save_item("טחינה", preferred_brand="הר ברכה")
    assert mem.lookup_preferred_brand("גבינה צהובה פרוס 28%") == "עמק"
    assert mem.lookup_preferred_brand("טחינה גולמית 500 גרם") == "הר ברכה"
    # Mid-title occurrence must NOT falsely inherit another staple's preferred_brand
    assert mem.lookup_preferred_brand("חומוס עם טחינה") is None

    # In-store-only vouchers tagged channel="both" must NOT apply to channel="online"
    dc = DiscountCache(cache_path=tmp_path / "disc.json", fid_db_path=tmp_path / "none.db")
    snap = {
        "generated_at_epoch": time.time(),
        "chains": {
            "tiv_taam": {
                "online": [
                    {
                        "id": "tt1",
                        "club_id": "cal",
                        "club_name_he": "כאל",
                        "title": "תווי קנייה ברשת טיב טעם ב ₪ 185 במקום ₪200",
                        "terms_summary": "למימוש בסניפים",
                        "channel": "both",
                        "original_price_nis": 200.0,
                        "club_price_nis": 185.0,
                        "is_fixed_bundle": False,
                    }
                ],
                "in_store": [
                    {
                        "id": "tt1",
                        "club_id": "cal",
                        "club_name_he": "כאל",
                        "title": "תווי קנייה ברשת טיב טעם ב ₪ 185 במקום ₪200",
                        "terms_summary": "למימוש בסניפים",
                        "channel": "both",
                        "original_price_nis": 200.0,
                        "club_price_nis": 185.0,
                        "is_fixed_bundle": False,
                    }
                ],
            }
        },
    }
    assert dc.best_quote_from_snapshot(snap, "tiv_taam", purchase_amount_nis=400.0, channel="online") is None
    in_store_q = dc.best_quote_from_snapshot(snap, "tiv_taam", purchase_amount_nis=400.0, channel="in_store")
    assert in_store_q is not None and in_store_q.discount_nis == 30.0


@pytest.mark.asyncio
async def test_supermcp_requests_standard_detail_and_registry_uses_actual_subtotal_for_vouchers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time
    from groceries_mcp.discounts import DiscountCache

    # 1. SuperMcpClient must send response_detail="standard" so non-recommended plans keep lines/promos
    client = SuperMcpClient()
    captured: list[dict[str, Any]] = []

    async def _fake_call(tool_name: str, arguments: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        captured.append(arguments)
        return {"plans": []}

    monkeypatch.setattr(client, "call_tool", _fake_call)
    await client.compare_basket_compact(["חלב 3%"])
    assert captured[0]["response_detail"] == "standard"
    await client.price_single_item("האגיס 5+", barcode="7290111346538")
    assert captured[1]["response_detail"] == "standard"
    assert captured[1]["items"] == [{"gtin": "7290111346538"}]

    # 2. resolve_basket must NOT unlock a 500 NIS fixed voucher using inflated imputed_full_basket_nis!
    dc = DiscountCache(cache_path=tmp_path / "disc2.json", fid_db_path=tmp_path / "none.db")
    dc._save_disk_cache(
        {
            "generated_at_epoch": time.time(),
            "fid_db_mtime": None,
            "wallet_clubs": ["htzone"],
            "chains": {
                "rami_levy": {
                    "online": [
                        {
                            "id": "rl500",
                            "club_id": "htzone",
                            "club_name_he": "הייטקזון",
                            "title": "שובר רמי לוי 500 ₪",
                            "channel": "both",
                            "original_price_nis": 500.0,
                            "club_price_nis": 475.0,
                            "is_fixed_bundle": False,
                        }
                    ],
                    "in_store": [],
                }
            },
        }
    )
    mem = GroceryMemory(tmp_path / "g4.db")
    reg = ProviderRegistry(discounts=dc)
    # Rami Levy only matches item A (300 NIS) and misses item B (250 NIS -> imputed=550 NIS, subtotal=300 NIS < 500!)
    reg.register(
        _StubProvider(
            ChainId.RAMI_LEVY,
            "רמי לוי",
            {
                "מוצר א": ProductMatch(
                    chain=ChainId.RAMI_LEVY, sku="1", name="מוצר א", price_nis=300.0,
                    unit_price_nis=300.0, unit_price_base="unit", pack_size_base=1.0, match_score=95.0,
                )
            },
        )
    )
    reg.register(
        _StubProvider(
            ChainId.SHUFERSAL,
            "שופרסל",
            {
                "מוצר א": ProductMatch(
                    chain=ChainId.SHUFERSAL, sku="10", name="מוצר א", price_nis=300.0,
                    unit_price_nis=300.0, unit_price_base="unit", pack_size_base=1.0, match_score=95.0,
                ),
                "מוצר ב": ProductMatch(
                    chain=ChainId.SHUFERSAL, sku="20", name="מוצר ב", price_nis=250.0,
                    unit_price_nis=250.0, unit_price_base="unit", pack_size_base=1.0, match_score=95.0,
                ),
            },
        )
    )
    res = await reg.resolve_basket(["מוצר א", "מוצר ב"], memory=mem, channel="online")
    rl_sum = next(s for s in res.chain_summaries if s.chain == ChainId.RAMI_LEVY)
    assert rl_sum.estimated_subtotal_nis == 300.0
    assert rl_sum.imputed_full_basket_nis == 550.0
    assert rl_sum.best_club_discount_nis == 0.0  # 300 < 500 voucher threshold!


@pytest.mark.asyncio
async def test_grocery_audit_cart_pack_size_adjustment_alignment_and_club_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time
    from groceries_mcp import server
    from groceries_mcp.discounts import DiscountCache
    from groceries_mcp.supermcp_client import DeliveryTerms

    mem = GroceryMemory(tmp_path / "audit.db")
    dc = DiscountCache(cache_path=tmp_path / "audit_disc.json", fid_db_path=tmp_path / "none.db")
    # Shufersal gets -38 NIS on >=500 NIS; Rami Levy gets 0 NIS
    dc._save_disk_cache(
        {
            "generated_at_epoch": time.time(),
            "fid_db_mtime": None,
            "wallet_clubs": ["htzone"],
            "chains": {
                "shufersal": {
                    "online": [
                        {
                            "id": "sh500",
                            "club_id": "htzone",
                            "club_name_he": "הייטקזון",
                            "title": "שובר שופרסל 500 ₪",
                            "channel": "both",
                            "original_price_nis": 500.0,
                            "club_price_nis": 462.0,
                            "is_fixed_bundle": False,
                        }
                    ],
                    "in_store": [],
                }
            },
        }
    )

    smcp = SuperMcpClient(enabled=True)

    async def _fake_terms(city: str = "Givatayim", *, trace_id: str | None = None) -> dict[str, DeliveryTerms]:
        return {
            "shufersal": DeliveryTerms("shufersal", "shufersal-online", 35.9, 150.0, None),
            "rami_levy": DeliveryTerms("rami_levy", "rami-levy-online", 35.9, 150.0, None),
        }

    async def _fake_compact(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"ok": True, "total_storefronts_evaluated": 2, "plans": []}

    monkeypatch.setattr(smcp, "get_delivery_terms", _fake_terms)
    monkeypatch.setattr(smcp, "compare_basket_compact", _fake_compact)

    reg = ProviderRegistry(supermcp=smcp, discounts=dc)
    reg.register(_MultiHitProvider(ChainId.SHUFERSAL, "שופרסל", {}))
    reg.register(
        _MultiHitProvider(
            ChainId.RAMI_LEVY,
            "רמי לוי",
            {
                # Cocoa: 300g Maya is cheaper/100g (7.0 vs 7.8) so ranked #1, but source is 150g -> audit picks 150g HaShef (11.7)!
                "קקאו 150 גרם": [
                    ProductMatch(
                        chain=ChainId.RAMI_LEVY, sku="maya300", name="אבקת קקאו מיה 300 גרם",
                        price_nis=21.0, unit_price_nis=7.0, unit_price_base="100g", pack_size_base=300.0, match_score=84.0,
                    ),
                    ProductMatch(
                        chain=ChainId.RAMI_LEVY, sku="hashef150", name="קקאו 150 גרם השף",
                        price_nis=11.7, unit_price_nis=7.8, unit_price_base="100g", pack_size_base=150.0, match_score=74.0,
                    ),
                ],
                # Soup with parenthetical note: tests parsed-query alignment + 500g vs 1kg pack qty doubling!
                'מרק זך 1 ק"ג': [
                    ProductMatch(
                        chain=ChainId.RAMI_LEVY, sku="soup500", name="מרק זך 500 גרם",
                        price_nis=245.0, unit_price_nis=49.0, unit_price_base="100g", pack_size_base=500.0, match_score=90.0,
                    )
                ],
            },
        )
    )
    monkeypatch.setattr(server, "_registry", reg)
    monkeypatch.setattr(server, "_memory", mem)
    monkeypatch.setattr(server, "_discounts", dc)
    monkeypatch.setattr(server, "_supermcp", smcp)

    res = await server.grocery_audit_cart(
        source_chain="shufersal",
        compare_chains=["rami_levy"],
        items=[
            # net_total_nis-only item + 150g size in title
            {"sku": "P_7296073749622", "name": "קקאו 150 גרם", "quantity": 1, "net_total_nis": 15.0},
            # 1kg soup with parenthetical note -> Rami Levy only has 500g (245 NIS) -> MUST price 2x500g = 490 NIS (not 1x245)!
            {"sku": "P_7290100685341", "name": "מרק זך 1 ק\"ג (ללא MSG)", "quantity": 1, "gross_total_nis": 505.0, "discount_nis": 0.0, "net_total_nis": 505.0},
        ],
        # Undelivered summary total == goods_net (520.0) -> must add Shufersal's 35.90 delivery fee (555.90)!
        official_total_with_delivery_nis=520.0,
        apply_discounts=True,
    )
    assert res["ok"] is True
    # Undelivered 520.0 got Shufersal's 35.90 delivery fee added -> 555.90 delivered, 517.90 after -38 club voucher!
    assert res["source_cart"]["delivery_fee_nis"] == 35.9
    assert res["source_cart"]["official_total_with_delivery_nis"] == 555.9
    assert res["source_cart"]["net_after_club_nis"] == 517.9

    rl = res["competitors"][0]
    assert rl["matched_count"] == 2
    # Cocoa picked 150g HaShef (11.7) instead of 300g Maya (21.0); 1kg soup priced 2x500g (490.0) -> 501.7 + 35.9 = 537.6!
    assert rl["same_items_competitor_nis"] == 501.7
    assert rl["effective_full_delivered_nis"] == 537.6
    # Pre-club Rami Levy is 18.30 NIS cheaper (537.6 vs 555.9), BUT after Shufersal's -38 NIS club voucher
    # Shufersal (517.9) beats Rami Levy (537.6) by 19.70 NIS -> MUST keep current cart!
    assert res["verdict"]["action"] == "keep_current_cart"
    assert res["top_fill_items"]["rami_levy"][0]["sku"] == "hashef150"
    assert res["top_fill_items"]["rami_levy"][1]["quantity"] == 2.0



