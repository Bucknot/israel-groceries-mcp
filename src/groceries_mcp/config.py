"""Configuration for groceries-mcp."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GroceriesConfig:
    state_dir: Path
    sessions_dir: Path
    logs_dir: Path
    db_path: Path
    food_mcp_sessions_dir: Path
    default_city: str = "Tel Aviv"
    default_lat: float = 32.0853
    default_lon: float = 34.7818
    default_lang: str = "he"
    rami_levy_store_id: str = "331"
    tiv_taam_retailer_id: int = 1062
    tiv_taam_branch_id: int = 924  # Central Israel online hub
    freshmarket_retailer_id: int = 1522
    freshmarket_branch_id: int = 2792  # Freshmarket online hub
    super_yuda_retailer_id: int = 1492
    super_yuda_branch_id: int = 2480  # Tel Aviv online hub
    wolt_market_slug: str = "wolt-market-bialik"
    victory_branch_id: str = ""
    supermcp_url: str = "https://supermcp.co.il/mcp"
    supermcp_enabled: bool = True
    # Optional local clubs-discount-tracking / fid-mcp API for club-voucher discounts
    fid_api_url: str = "http://127.0.0.1:8765"
    fid_discounts_enabled: bool = True
    discounts_cache_ttl_seconds: float = 21600.0  # 6 hours (auto-invalidates when DB updates)
    # Specialty produce chains (defaults for Central Israel online delivery)
    adon_leon_base_url: str = "https://www.adonleonkatz.co.il"
    freshuk_base_url: str = "https://www.freshuk.co.il"
    noy_hasade_base_url: str = "https://noyhasade.co.il"
    noy_hasade_api_url: str = "https://api.noyhasade.co.il/api"
    meshek_meller_base_url: str = "https://meshekmeller.co.il"
    tzahile_base_url: str = "https://tzahile.co.il"
    carmella_base_url: str = "https://www.carmella.co.il"
    shookit_base_url: str = "https://www.shookit.com"
    produce_catalog_ttl_seconds: float = 900.0
    http_timeout_seconds: float = 12.0
    max_concurrency: int = 6

    @classmethod
    def load(cls) -> GroceriesConfig:
        state_dir = Path(
            os.environ.get(
                "GROCERIES_MCP_STATE_DIR",
                str(Path.home() / ".local" / "state" / "groceries-mcp"),
            )
        ).expanduser()
        state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        sessions_dir = state_dir / "sessions"
        sessions_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        logs_dir = state_dir / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        food_sessions = Path(
            os.environ.get(
                "FOOD_MCP_STATE_DIR",
                str(Path.home() / ".local" / "state" / "food-mcp"),
            )
        ).expanduser() / "sessions"
        return cls(
            state_dir=state_dir,
            sessions_dir=sessions_dir,
            logs_dir=logs_dir,
            db_path=state_dir / "groceries.db",
            food_mcp_sessions_dir=food_sessions,
            default_city=os.environ.get("GROCERIES_DEFAULT_CITY", "Tel Aviv"),
            default_lat=float(os.environ.get("GROCERIES_DEFAULT_LAT", "32.0853")),
            default_lon=float(os.environ.get("GROCERIES_DEFAULT_LON", "34.7818")),
            default_lang=os.environ.get("GROCERIES_DEFAULT_LANG", "he"),
            rami_levy_store_id=os.environ.get("RAMI_LEVY_STORE_ID", "331"),
            tiv_taam_branch_id=int(os.environ.get("TIV_TAAM_BRANCH_ID", "924")),
            freshmarket_branch_id=int(os.environ.get("FRESHMARKET_BRANCH_ID", "2792")),
            super_yuda_branch_id=int(os.environ.get("SUPER_YUDA_BRANCH_ID", "2480")),
            wolt_market_slug=os.environ.get("WOLT_MARKET_SLUG", "wolt-market-bialik"),
            victory_branch_id=os.environ.get("VICTORY_BRANCH_ID", ""),
            supermcp_url=os.environ.get("SUPERMCP_URL", "https://supermcp.co.il/mcp"),
            supermcp_enabled=os.environ.get("SUPERMCP_ENABLED", "true").strip().lower() not in ("0", "false", "no"),
            fid_api_url=os.environ.get("FID_API_URL", "http://127.0.0.1:8765").rstrip("/"),
            fid_discounts_enabled=os.environ.get("FID_DISCOUNTS_ENABLED", "true").strip().lower() not in ("0", "false", "no"),
            adon_leon_base_url=os.environ.get("ADON_LEON_BASE_URL", "https://www.adonleonkatz.co.il").rstrip("/"),
        )


# Fallback online delivery terms for supermarket chains not always returned by SuperMCP.
# Format: chain_id -> (delivery_fee_nis, min_order_nis, free_delivery_threshold_nis, note)
SUPERMARKET_DELIVERY_DEFAULTS: dict[str, tuple[float | None, float | None, float | None, str]] = {
    "freshmarket": (29.9, 150.0, None, "Estimated online delivery (verify at checkout)"),
    "yochananof": (29.9, 250.0, None, "Estimated online delivery (verify at checkout)"),
    "super_yuda": (29.9, 150.0, None, "Estimated online delivery (verify at checkout)"),
}


# Default online delivery terms for specialty produce chains (SuperMCP only covers supermarkets).
# Format: chain_id -> (delivery_fee_nis, min_order_nis, free_delivery_threshold_nis, note)
PRODUCE_DELIVERY_DEFAULTS: dict[str, tuple[float | None, float | None, float | None, str]] = {
    "freshuk": (25.0, 150.0, None, "Reduced delivery over 300 ₪ (verify at checkout)"),
    "adon_leon": (25.0, 100.0, 350.0, "Free delivery over 350 ₪ (verify at checkout)"),
    "noy_hasade": (28.0, 180.0, None, "Online refrigerated delivery (verify at checkout)"),
    "meshek_meller": (29.0, 150.0, 350.0, "Verify delivery slot at checkout"),
    "tzahile": (29.0, 150.0, None, "Dynamic delivery fee by address at checkout"),
    "carmella": (30.0, None, None, "Daily Sun-Thu delivery; no strict minimum"),
    "shookit": (30.0, 150.0, 399.0, "Sun-Thu delivery; free over 399 ₪"),
}
