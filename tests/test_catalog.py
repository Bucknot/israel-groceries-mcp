"""Unit tests for the canonical Israeli Grocery Catalog (FTS5 autocomplete, generic queries, bulk matching)."""

from __future__ import annotations

import json
from pathlib import Path

from groceries_mcp.catalog import IsraeliCatalog, build_generic_query


def _seed_sample_catalog(db_path: Path) -> IsraeliCatalog:
    cat = IsraeliCatalog(db_path)
    sample_rows = [
        (
            "7290004127329", "7290004127329", "קוטג' תנובה 5% שומן 250 גרם",
            "קוטג' 5% 250 גרם", "תנובה", 250.0, "גרם", "250 גרם", "unit",
            0, 0, 0, 8, json.dumps(["rami_levy", "shufersal", "tiv_taam", "carrefour", "yochananof", "freshmarket", "osher_ad", "ampm"]),
            5.9, 6.7, 6.2, "https://img.rami-levy.co.il/product/7290004127329/small.jpg",
            "קוטג תנובה 5% 250 גרם", "קוטג תנובה 5% שומן 250 גרם",
        ),
        (
            "7290004131074", "7290004131074", "חלב תנובה 3% 1 ליטר",
            "חלב 3% 1 ליטר", "תנובה", 1.0, "ליטר", "1 ליטר", "unit",
            0, 0, 0, 8, json.dumps(["rami_levy", "shufersal", "tiv_taam", "carrefour", "yochananof", "freshmarket", "osher_ad", "ampm"]),
            7.2, 7.35, 7.28, "https://img.rami-levy.co.il/product/7290004131074/small.jpg",
            "חלב 3% 1 ליטר תנובה", "חלב תנובה 3% 1 ליטר",
        ),
        (
            "7290000066318", "7290000066318", "במבה אסם 80 גרם",
            "במבה 80 גרם", "אסם", 80.0, "גרם", "80 גרם", "unit",
            0, 0, 0, 7, json.dumps(["rami_levy", "shufersal", "tiv_taam"]),
            3.9, 4.9, 4.4, "https://img.rami-levy.co.il/product/7290000066318/small.jpg",
            "במבה 80 גרם אסם", "במבה אסם 80 גרם",
        ),
        (
            "produce:tomato", None, "עגבניות",
            "עגבניות", None, 1.0, "ק\"ג", "1 ק\"ג", "kg",
            1, 1, 0, 8, json.dumps(["rami_levy", "shufersal"]),
            None, None, None, None,
            "עגבניה עגבניות tomato tomatoes", "עגבניות",
        ),
    ]
    with cat._connect() as conn:
        conn.executemany(
            """
            INSERT INTO products (
                id, barcode, name, generic_name, brand,
                size_qty, size_unit, size_label, unit,
                is_weighted, is_produce, is_private_label,
                chain_count, chains_json,
                min_price_nis, max_price_nis, median_price_nis,
                image_url, aliases, search_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            sample_rows,
        )
        conn.executemany(
            "INSERT INTO products_fts (id, search_text, brand, aliases, barcode) VALUES (?, ?, ?, ?, ?)",
            [(r[0], r[19], r[4] or "", r[18], r[1] or "") for r in sample_rows],
        )
        conn.commit()
    return cat


def test_build_generic_query_strips_brand_and_keeps_iconic() -> None:
    assert build_generic_query("קוטג' תנובה 5% שומן 250 ג' בד\"צ", "תנובה", "250 גרם") == "קוטג' 5% 250 ג'"
    assert build_generic_query("חלב תנובה 3% שומן 1", "תנובה", "1 ליטר") == "חלב 3% 1 ליטר"
    # Iconic products keep their identity even when brand == product name
    assert "קוקה קולה" in build_generic_query("קוקה קולה 1.5 ליטר", "קוקה קולה", "1.5 ליטר")
    assert "במבה" in build_generic_query("במבה 80 גרם", "במבה", "80 גרם")


def test_catalog_search_hebrew_english_and_barcode(tmp_path: Path) -> None:
    cat = _seed_sample_catalog(tmp_path / "catalog.db")

    # Hebrew prefix
    hits = cat.search("קוטג", limit=5)
    assert hits and hits[0]["barcode"] == "7290004127329"

    # English alias -> Hebrew
    milk_hits = cat.search("milk", limit=5)
    assert milk_hits and milk_hits[0]["barcode"] == "7290004131074"

    # Fresh produce English & Hebrew
    tom_hits = cat.search("tomato", limit=5)
    assert tom_hits and tom_hits[0]["is_produce"] is True
    assert tom_hits[0]["unit"] == "kg"

    # Exact barcode
    bc_hits = cat.search("7290004127329", limit=5)
    assert len(bc_hits) == 1 and bc_hits[0]["name"].startswith("קוטג'")


def test_catalog_match_bulk(tmp_path: Path) -> None:
    cat = _seed_sample_catalog(tmp_path / "catalog.db")
    res = cat.match_bulk(["חלב 3% x2", "קוטג' 5%", "עגבניות 1.5 ק\"ג"])
    assert len(res) == 3
    assert res[0]["best"]["barcode"] == "7290004131074"
    assert res[0]["quantity"] == 2.0
    assert res[1]["best"]["barcode"] == "7290004127329"
    assert res[2]["best"]["is_produce"] is True
    assert res[2]["quantity"] == 1.5
    assert res[2]["unit"] == "kg"
