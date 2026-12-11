"""Unit tests for local persistent fid-mcp club-discount cache and net-effective ranking."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from groceries_mcp.adapters.base import GroceryProvider
from groceries_mcp.adapters.registry import ProviderRegistry
from groceries_mcp.discounts import DiscountCache, compute_offer_savings_nis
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


def test_compute_offer_savings_nis_math() -> None:
    # 1. Percentage discount with cap (e.g. Behatsdaa 20% at Shufersal, cap 1500)
    pct_offer = {
        "title": "תו קנייה בהצדעה @ שופרסל",
        "discount_percent": 20.0,
        "max_discount_nis": 1500.0,
    }
    assert compute_offer_savings_nis(pct_offer, 400.0) == (80.0, 20.0)

    # 2. Fixed-denomination voucher (500 NIS for 475 NIS -> 25 NIS off only when subtotal >= 500)
    voucher_offer = {
        "title": "התו המלא רמי לוי 500 ₪",
        "original_price_nis": 500.0,
        "club_price_nis": 475.0,
        "discount_percent": 5.0,
        "discount_amount_nis": 25.0,
    }
    assert compute_offer_savings_nis(voucher_offer, 350.0) == (0.0, None)
    assert compute_offer_savings_nis(voucher_offer, 520.0) == (25.0, 4.8)
    assert compute_offer_savings_nis(voucher_offer, 1050.0) == (50.0, 4.8)

    # 3. Fixed-bundle box (e.g. Freshuk pre-set box) -> never subtracted from custom cart
    bundle_offer = {
        "title": "פרשוק - סלי פירות וירקות – מארז משפחתי מהודר",
        "original_price_nis": 185.0,
        "club_price_nis": 109.0,
        "discount_percent": 41.1,
    }
    assert compute_offer_savings_nis(bundle_offer, 200.0) == (0.0, None)

    # 4. Min spend enforcement
    min_offer = {"title": "הנחה 10%", "discount_percent": 10.0, "min_spend_nis": 300.0}
    assert compute_offer_savings_nis(min_offer, 250.0) == (0.0, None)
    assert compute_offer_savings_nis(min_offer, 300.0) == (30.0, 10.0)


def test_extract_valid_offers_rejects_unresolved_fuzzy_matches(tmp_path: Path) -> None:
    cache = DiscountCache(cache_path=tmp_path / "cache.json")
    # Unresolved merchant (like Adon Leon returning a dog leash from another merchant)
    bad_resp = {
        "resolved_merchants": [],
        "best_deal": {
            "id": "x1",
            "merchant_id": "m_unrelated",
            "title": "חבל משיכה ענק",
            "discount_percent": 20.0,
        },
    }
    assert cache._extract_valid_offers(bad_resp) == []

    # Resolved merchant
    good_resp = {
        "resolved_merchants": [{"id": "shufersal", "canonical_name_he": "שופרסל"}],
        "best_deal": {
            "id": "s1",
            "merchant_id": "shufersal",
            "club_id": "behatsdaa",
            "club_name_he": "בהצדעה",
            "title": "תו קנייה בהצדעה @ שופרסל",
            "discount_percent": 20.0,
            "max_discount_nis": 1500.0,
            "double_discount_allowed": True,
            "channel": "both",
        },
    }
    extracted = cache._extract_valid_offers(good_resp)
    assert len(extracted) == 1
    assert extracted[0]["club_name_he"] == "בהצדעה"


def test_disk_cache_permissions_and_fid_db_mtime_invalidation(tmp_path: Path) -> None:
    fake_db = tmp_path / "fid.db"
    fake_db.write_bytes(b"v1")
    cache_file = tmp_path / "club_discounts_cache.json"
    cache = DiscountCache(cache_path=cache_file, fid_db_path=fake_db, ttl_seconds=3600.0)

    payload = {
        "generated_at_epoch": time.time(),
        "fid_db_mtime": fake_db.stat().st_mtime,
        "wallet_clubs": ["behatsdaa"],
        "chains": {"shufersal": {"online": [], "in_store": []}},
    }
    cache._save_disk_cache(payload)
    assert (os.stat(cache_file).st_mode & 0o777) == 0o600
    assert cache._is_fresh(cache._load_disk_cache()) is True

    # Simulate nightly fid-sync.timer updating fid.db
    newer_mtime = fake_db.stat().st_mtime + 10.0
    os.utime(fake_db, (newer_mtime, newer_mtime))
    assert cache._is_fresh(cache._load_disk_cache()) is False


class _PriceStub(GroceryProvider):
    def __init__(self, cid: ChainId, name: str, price: float) -> None:
        self.chain_id = cid
        self.display_name = name
        self.category = ChainCategory.SUPERMARKET
        self.capabilities = ChainCapabilities()
        self._price = price

    async def status(self) -> ChainStatus:
        return ChainStatus(chain=self.chain_id, display_name=self.display_name, authenticated=False, capabilities=self.capabilities)

    async def search_products(self, query: str, *, barcode=None, preferred_brand=None, limit=5) -> list[ProductMatch]:
        return [
            ProductMatch(
                chain=self.chain_id,
                sku=f"{self.chain_id.value}-1",
                name=query,
                price_nis=self._price,
                unit_price_nis=self._price,
                unit_price_base="unit",
                pack_size_base=1.0,
                match_score=99.0,
            )
        ]

    async def fill_cart(self, items: list[CartItemRequest], *, mode: str = "replace") -> CartFillResult:
        return CartFillResult(chain=self.chain_id, display_name=self.display_name, mode="browser_handoff", synced_to_store=False, checkout_url="https://x", cart_url="https://x")


@pytest.mark.asyncio
async def test_registry_ranks_by_net_effective_total_after_cached_discount(tmp_path: Path) -> None:
    cache_file = tmp_path / "club_discounts_cache.json"
    dcache = DiscountCache(cache_path=cache_file, fid_db_path=tmp_path / "no_fid.db", ttl_seconds=3600.0)
    dcache._save_disk_cache(
        {
            "generated_at_epoch": time.time(),
            "fid_db_mtime": None,
            "wallet_clubs": ["behatsdaa"],
            "chains": {
                "shufersal": {
                    "online": [
                        {
                            "id": "s1",
                            "club_id": "behatsdaa",
                            "club_name_he": "בהצדעה",
                            "title": "תו קנייה בהצדעה @ שופרסל",
                            "discount_percent": 20.0,
                            "max_discount_nis": 1500.0,
                            "double_discount_allowed": True,
                            "is_fixed_bundle": False,
                            "channel": "both",
                        }
                    ],
                    "in_store": [],
                },
                "rami_levy": {"online": [], "in_store": []},
            },
        }
    )

    memory = GroceryMemory(tmp_path / "groceries.db")
    reg = ProviderRegistry(discounts=dcache)
    # Rami Levy raw = 100 NIS, Shufersal raw = 110 NIS -> after 20% Behatsdaa discount, Shufersal net = 88 NIS (wins!)
    reg.register(_PriceStub(ChainId.RAMI_LEVY, "רמי לוי", 100.0))
    reg.register(_PriceStub(ChainId.SHUFERSAL, "שופרסל", 110.0))

    res = await reg.resolve_basket(["חלב 3%"], memory=memory, channel="online")
    assert res.chain_summaries[0].chain == ChainId.SHUFERSAL
    assert res.chain_summaries[0].best_club_name == "בהצדעה"
    assert res.chain_summaries[0].best_club_discount_nis == 22.0
    assert res.chain_summaries[0].net_effective_total_nis == 88.0
    assert res.chain_summaries[1].chain == ChainId.RAMI_LEVY
    assert res.chain_summaries[1].net_effective_total_nis == 100.0


def test_shookit_unlisted_merchant_direct_offer_extracted_and_single_use_capped(tmp_path):
    cache = DiscountCache(cache_path=tmp_path / "cache.json")
    raw = {
        "resolved_merchants": [],
        "my_wallet_deals": [
            {
                "id": "shk1",
                "kind": "direct_offer",
                "club_id": "behatsdaa",
                "club_name_he": "בהצדעה",
                "title": "Shookit- שובר בשווי 50 ₪/80 ₪ לאתר למימוש חד פעמי – שוקיט",
                "original_price_nis": 80.0,
                "club_price_nis": 60.0,
                "in_user_wallet": True,
            },
            {
                "id": "bogus1",
                "kind": "direct_offer",
                "club_id": "behatsdaa",
                "club_name_he": "בהצדעה",
                "title": "שובר לחנות בגדים לא קשורה",
                "original_price_nis": 100.0,
                "club_price_nis": 70.0,
                "in_user_wallet": True,
            },
        ],
    }
    valid = cache._extract_valid_offers(raw, chain_id="shookit")
    assert len(valid) == 1
    assert valid[0]["id"] == "shk1"
    # Single-use voucher capped to 1 per order (-20 NIS) even at 250 NIS basket
    sav, pct = compute_offer_savings_nis(valid[0], 250.0)
    assert sav == 20.0
    assert pct == 8.0


def test_produce_chips_and_vinaigrette_penalized_and_multipack_and_dietary():
    from groceries_mcp.adapters.base import compute_unit_price, score_product_match
    from groceries_mcp.parser import check_dietary_warning

    # Processed produce derivatives with apostrophes or vinaigrette must be heavily penalized
    assert score_product_match("תפוחים", "צ'יפס תפוחים קראנצ'י השדה אורגני 20 גרם") < 50.0
    assert score_product_match("בננות", "בננה צ'יפס") < 50.0
    assert score_product_match("מלפפונים", "ויניגרט מלפפונים- 265 גר'") < 50.0

    # Multipack 5*25g with per-bar API weight_value=25 should compute 125g total (15.12/100g, not 75.60/100g)
    up, base, pack, _ = compute_unit_price(
        18.9, name="פרי חטיפי תמרים וקוקוס 5*25גר", weight_value=25, weight_uom="g"
    )
    assert pack == 125.0
    assert base == "100g"
    assert up == 15.12

    # Dietary false positives fixed while real meat/poultry warnings preserved
    assert check_dietary_warning("חלב 3% בבקבוק — חלב בקר מפוסטר") is None
    assert check_dietary_warning("טונה בשמן צמחי (סטייק טונה)") is None
    assert check_dietary_warning("אבקת מרק עוף") is not None

