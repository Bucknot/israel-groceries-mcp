"""SQLite household grocery memory: preferred SKUs per chain, dietary rules, and past baskets."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from .parser import normalize_query


class GroceryMemory:
    """Persistent SQLite memory so groceries-mcp learns a household's exact SKUs & brands."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS product_memory (
                    query_norm TEXT PRIMARY KEY,
                    display_query TEXT NOT NULL,
                    canonical_barcode TEXT,
                    preferred_brand TEXT,
                    chain_skus_json TEXT NOT NULL DEFAULT '{}',
                    notes TEXT DEFAULT '',
                    use_count INTEGER NOT NULL DEFAULT 1,
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS household_rules (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cart_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chain TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    item_count INTEGER NOT NULL,
                    subtotal_nis REAL NOT NULL,
                    items_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                """
            )
            # Seed default household rules if missing
            defaults = {
                "vegetarian_member": {"enabled": False, "member": "", "note": ""},
                "preferred_chains": [
                    "shufersal",
                    "rami_levy",
                    "tiv_taam",
                    "wolt_market",
                    "victory",
                    "yochananof",
                    "freshmarket",
                    "super_yuda",
                    "carrefour",
                    "hazi_hinam",
                ],
                "city": "Tel Aviv",
            }
            now = int(time.time())
            for k, v in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO household_rules(key, value_json, updated_at) VALUES (?, ?, ?)",
                    (k, json.dumps(v, ensure_ascii=False), now),
                )

    def lookup_item(self, query: str) -> dict[str, Any] | None:
        q_norm = normalize_query(query)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM product_memory WHERE query_norm = ?",
                (q_norm,),
            ).fetchone()
        if not row:
            return None
        return {
            "query_norm": row["query_norm"],
            "display_query": row["display_query"],
            "canonical_barcode": row["canonical_barcode"],
            "preferred_brand": row["preferred_brand"],
            "chain_skus": json.loads(row["chain_skus_json"] or "{}"),
            "notes": row["notes"] or "",
            "use_count": row["use_count"],
        }

    def lookup_preferred_brand(self, query: str) -> str | None:
        """Look up a saved household `preferred_brand` matching `query` (exact or whole-token staple prefix,
        e.g. 'גבינה צהובה פרוס 28%' inherits preferred_brand='עמק' from saved staple 'גבינה צהובה').
        """
        exact = self.lookup_item(query)
        if exact and exact.get("preferred_brand"):
            return str(exact["preferred_brand"])
        q_norm = normalize_query(query)
        q_split = q_norm.split()
        if not q_split:
            return None
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT query_norm, preferred_brand FROM product_memory WHERE preferred_brand IS NOT NULL AND TRIM(preferred_brand) != ''"
            ).fetchall()
        best_brand: str | None = None
        best_token_count = 0
        for r in rows:
            mem_tokens = str(r["query_norm"] or "").split()
            # Leading-token prefix only ("גבינה צהובה פרוס" inherits "גבינה צהובה"), never a
            # mid-title subset ("חומוס עם טחינה" must NOT inherit the brand saved for "טחינה").
            if mem_tokens and q_split[: len(mem_tokens)] == mem_tokens:
                if len(mem_tokens) > best_token_count:
                    best_token_count = len(mem_tokens)
                    best_brand = str(r["preferred_brand"]).strip()
        return best_brand or None

    def save_item(
        self,
        query: str,
        *,
        canonical_barcode: str | None = None,
        preferred_brand: str | None = None,
        chain_skus: dict[str, dict[str, Any]] | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        q_norm = normalize_query(query)
        now = int(time.time())
        existing = self.lookup_item(query)
        merged_skus: dict[str, Any] = dict(existing["chain_skus"]) if existing else {}
        if chain_skus:
            for ch, meta in chain_skus.items():
                merged_skus[ch] = meta

        barcode = canonical_barcode or (existing["canonical_barcode"] if existing else None)
        brand = preferred_brand if preferred_brand is not None else (existing["preferred_brand"] if existing else None)
        final_notes = notes if notes is not None else (existing["notes"] if existing else "")
        use_count = (existing["use_count"] + 1) if existing else 1

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO product_memory(
                    query_norm, display_query, canonical_barcode, preferred_brand,
                    chain_skus_json, notes, use_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(query_norm) DO UPDATE SET
                    display_query = excluded.display_query,
                    canonical_barcode = COALESCE(excluded.canonical_barcode, product_memory.canonical_barcode),
                    preferred_brand = COALESCE(excluded.preferred_brand, product_memory.preferred_brand),
                    chain_skus_json = excluded.chain_skus_json,
                    notes = excluded.notes,
                    use_count = excluded.use_count,
                    updated_at = excluded.updated_at
                """,
                (
                    q_norm,
                    query.strip(),
                    barcode,
                    brand,
                    json.dumps(merged_skus, ensure_ascii=False),
                    final_notes,
                    use_count,
                    now,
                ),
            )
        return self.lookup_item(query) or {}

    def delete_item(self, query: str) -> bool:
        q_norm = normalize_query(query)
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM product_memory WHERE query_norm = ?", (q_norm,))
            return cur.rowcount > 0

    def list_items(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM product_memory ORDER BY use_count DESC, updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "query": r["display_query"],
                "canonical_barcode": r["canonical_barcode"],
                "preferred_brand": r["preferred_brand"],
                "chain_skus": json.loads(r["chain_skus_json"] or "{}"),
                "notes": r["notes"] or "",
                "use_count": r["use_count"],
            }
            for r in rows
        ]

    def get_rules(self) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM household_rules").fetchall()
        return {r["key"]: json.loads(r["value_json"]) for r in rows}

    def set_rule(self, key: str, value: Any) -> dict[str, Any]:
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO household_rules(key, value_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), now),
            )
        return {"key": key, "value": value}

    def record_cart_fill(
        self,
        *,
        chain: str,
        mode: str,
        subtotal_nis: float,
        items: list[dict[str, Any]],
    ) -> int:
        now = int(time.time())
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO cart_history(chain, mode, item_count, subtotal_nis, items_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (chain, mode, len(items), round(subtotal_nis, 2), json.dumps(items, ensure_ascii=False), now),
            )
            return int(cur.lastrowid or 0)

    def get_cart_history(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM cart_history ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "chain": r["chain"],
                "mode": r["mode"],
                "item_count": r["item_count"],
                "subtotal_nis": r["subtotal_nis"],
                "items": json.loads(r["items_json"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
