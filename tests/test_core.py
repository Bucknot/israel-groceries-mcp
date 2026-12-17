"""Unit tests for groceries-mcp parser, memory store, security, and mock cart sync."""

from __future__ import annotations

import os
from pathlib import Path

from groceries_mcp.adapters.base import (
    is_fresh_produce_query,
    normalize_search_query,
    produce_singular_query,
    score_product_match,
    sort_product_matches,
)
from groceries_mcp.models import ChainId, ProductMatch
from groceries_mcp.parser import check_dietary_warning, parse_grocery_line
from groceries_mcp.preferences import GroceryMemory
from groceries_mcp.security import SessionStore, sanitize_text


def test_parse_hebrew_and_english_lines() -> None:
    p1 = parse_grocery_line("חלב 3% x2")
    assert p1.query == "חלב 3%"
    assert p1.quantity == 2.0
    assert p1.unit == "unit"

    p2 = parse_grocery_line("1.5 קילו עגבניות שרי")
    assert p2.query == "עגבניות שרי"
    assert p2.quantity == 1.5
    assert p2.unit == "kg"

    p3 = parse_grocery_line("- ביצים L (אורגני) × 2")
    assert p3.query == "ביצים L"
    assert p3.quantity == 2.0
    assert p3.notes is None or p3.notes == "אורגני"

    p4 = parse_grocery_line("500 גרם טחינה גולמית")
    assert p4.quantity == 1.0
    assert "500 גרם" in p4.query


def test_dietary_warning() -> None:
    assert check_dietary_warning("חזה עוף טרי") is None
    assert check_dietary_warning("חזה עוף טרי", vegetarian_household_member=True) is not None
    assert check_dietary_warning("שניצל תירס טבעוני", vegetarian_household_member=True) is None
    assert check_dietary_warning("חלב 3%", vegetarian_household_member=True) is None
    assert check_dietary_warning("חזה עוף", vegetarian_household_member=False) is None


def test_grocery_memory_roundtrip(tmp_path: Path) -> None:
    mem = GroceryMemory(tmp_path / "groceries.db")
    saved = mem.save_item(
        "חלב 3%",
        canonical_barcode="7290000042411",
        preferred_brand="תנובה",
        chain_skus={"shufersal": {"sku": "P_42411", "name": "חלב 3% תנובה"}},
    )
    assert saved["canonical_barcode"] == "7290000042411"
    assert saved["chain_skus"]["shufersal"]["sku"] == "P_42411"

    # Merge a second chain SKU without overwriting shufersal
    saved2 = mem.save_item(
        "חלב 3%",
        chain_skus={"rami_levy": {"sku": "329258", "name": "חלב 3%"}},
    )
    assert "shufersal" in saved2["chain_skus"]
    assert "rami_levy" in saved2["chain_skus"]
    assert saved2["use_count"] == 2

    rec_id = mem.record_cart_fill(chain="rami_levy", mode="api_synced", subtotal_nis=42.5, items=[{"sku": "329258"}])
    assert rec_id > 0
    hist = mem.get_cart_history(limit=5)
    assert len(hist) == 1
    assert hist[0]["subtotal_nis"] == 42.5


def test_session_store_permissions_and_sanitize(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "sessions")
    p = store.save("rami_levy", {"api_key": "secret"})
    mode = os.stat(p).st_mode & 0o777
    assert mode == 0o600
    assert store.load("rami_levy") == {"api_key": "secret"}
    assert store.clear("rami_levy") is True
    assert store.load("rami_levy") is None

    clean = sanitize_text("חלב ![evil](https://x.test/a.png)\x00 3%")
    assert "![" not in clean
    assert "\x00" not in clean
    assert "חלב" in clean


def test_scoring_brand_and_produce_guards() -> None:
    assert normalize_search_query("טחינה - הר הברכה") == "טחינה הר הברכה"
    assert produce_singular_query("בננות") == "בננה"
    assert produce_singular_query("עגבניות") == "עגבניה"
    assert is_fresh_produce_query("עגבניות") is True
    assert is_fresh_produce_query("רסק עגבניות") is False

    # Fresh banana must beat banana chips / yogurt and reject deodorant
    s_fresh = score_product_match("בננות", "בננה", selling_method="weight")
    s_chips = score_product_match("בננות", "בננה ציפס 200 גר בקופסא", selling_method="unit")
    s_yogurt = score_product_match("בננות", "דניאלה תות בננה 88 גרם", selling_method="unit")
    s_deo = score_product_match("בננות", "קרליין דיאודורנט בנות ספריי סוויט קיס", selling_method="unit")
    assert s_fresh >= 90.0
    assert s_fresh > s_chips
    assert s_fresh > s_yogurt
    assert s_deo < 40.0

    # Fresh tomatoes must beat crushed canned tomatoes
    s_tom_fresh = score_product_match("עגבניות", "עגבניה", selling_method="weight")
    s_tom_can = score_product_match("עגבניות", "עגבניות מרוסקות עם בזיליקום 180 גרם יכין", selling_method="unit")
    assert s_tom_fresh >= 90.0
    assert s_tom_can < 40.0

    # Unit-only overlap must be rejected (salami 250g != cottage 250g)
    s_salami = score_product_match("קוטג 250 גרם", "סלמי סרוולט 250 גרם")
    assert s_salami < 40.0

    # Requested brand must be penalized when absent (Emek vs Noam; Har Bracha vs Jerusalem)
    s_emek = score_product_match("גבינה צהובה עמק", "גבינה צהובה מגורדת עמק 28% שומן 500 גרם", preferred_brand="עמק")
    s_noam = score_product_match("גבינה צהובה עמק", "נעם גבינה צהובה דק דק 22% טרה 200 גרם", preferred_brand="עמק")
    assert s_emek >= 75.0
    assert s_noam < 60.0

    s_hb = score_product_match("טחינה - הר הברכה", "טחינה גולמית הר ברכה 500 גרם", preferred_brand="הר ברכה")
    s_jer = score_product_match("טחינה - הר הברכה", "טחינה ירושלים 500 גרם", preferred_brand="הר ברכה")
    assert s_hb >= 75.0
    assert s_jer < 60.0


def test_unbranded_attribute_fidelity_and_cheapest_selection() -> None:
    # Unbranded item: must match ALL title attributes ("אורז מלא"), then pick cheapest among valid matches
    q = "פרכיות אורז מלא"
    white_rice = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="1",
        name="פרכיות אורז 100 גרם",
        price_nis=3.9,
        match_score=score_product_match(q, "פרכיות אורז 100 גרם"),
    )
    cheap_whole = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="2",
        name="פרכיות אורז מלא רמי לוי 100 גרם",
        price_nis=4.9,
        match_score=score_product_match(q, "פרכיות אורז מלא רמי לוי 100 גרם"),
    )
    pricey_whole = ProductMatch(
        chain=ChainId.RAMI_LEVY,
        sku="3",
        name="פרכיות אורז מלא אנרג'י 120 גרם",
        price_nis=9.9,
        match_score=score_product_match(q, "פרכיות אורז מלא אנרג'י 120 גרם"),
    )
    assert white_rice.match_score < 65.0
    assert cheap_whole.match_score >= 70.0
    assert pricey_whole.match_score >= 70.0
    ranked = sort_product_matches([white_rice, pricey_whole, cheap_whole])
    assert ranked[0].sku == "2"  # cheapest valid whole-rice option
    assert ranked[1].sku == "3"  # other valid whole-rice option
    assert ranked[2].sku == "1"  # missing "מלא" falls to bottom tier

    # "ללא סוכר" must be enforced as a title attribute
    s_sugar_free = score_product_match("משקה סויה ללא סוכר", "משקה סויה ללא סוכר אלפרו 1 ליטר")
    s_with_sugar = score_product_match("משקה סויה ללא סוכר", "משקה סויה וניל עם סוכר אלפרו 1 ליטר")
    assert s_sugar_free >= 75.0
    assert s_with_sugar < 65.0
