"""Pydantic v2 models for groceries-mcp."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ChainCategory(str, Enum):
    SUPERMARKET = "supermarket"
    PRODUCE = "produce"


class ChainId(str, Enum):
    # Supermarket chains
    RAMI_LEVY = "rami_levy"
    SHUFERSAL = "shufersal"
    TIV_TAAM = "tiv_taam"
    WOLT_MARKET = "wolt_market"
    VICTORY = "victory"
    YOCHANANOF = "yochananof"
    FRESHMARKET = "freshmarket"
    SUPER_YUDA = "super_yuda"
    CARREFOUR = "carrefour"
    HAZI_HINAM = "hazi_hinam"
    # Specialty fresh produce chains (ירקות ופירות)
    FRESHUK = "freshuk"
    ADON_LEON = "adon_leon"
    NOY_HASADE = "noy_hasade"
    MESHEK_MELLER = "meshek_meller"
    TZAHILE = "tzahile"
    CARMELLA = "carmella"
    SHOOKIT = "shookit"


class ChainCapabilities(BaseModel):
    catalog_api: bool = True
    barcode_lookup: bool = True
    cart_api: bool = False
    cart_read_api: bool = False
    browser_manifest: bool = True
    notes: str = ""


class ChainStatus(BaseModel):
    chain: ChainId
    display_name: str
    category: ChainCategory = ChainCategory.SUPERMARKET
    authenticated: bool
    store_context: str | None = None
    capabilities: ChainCapabilities
    auth_hint: str | None = None
    error: str | None = None


class ParsedGroceryItem(BaseModel):
    raw: str
    query: str
    quantity: float = Field(default=1.0, gt=0)
    unit: str = "unit"  # unit | kg | g | l | ml | pack
    notes: str | None = None


class ProductMatch(BaseModel):
    chain: ChainId
    sku: str
    name: str
    price_nis: float
    barcode: str | None = None
    brand: str | None = None
    price_per_unit: str | None = None
    unit_price_nis: float | None = None  # Normalized NIS per unit_price_base (100g, 100ml, or 1 unit)
    unit_price_base: str | None = None  # "100g" | "100ml" | "unit"
    pack_size_base: float | None = None  # Pack size in grams, ml, or count
    selling_method: str = "unit"  # unit | weight
    available: bool = True
    product_url: str | None = None
    match_score: float = 0.0
    from_memory: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class ResolvedItem(BaseModel):
    raw: str
    query: str
    quantity: float = 1.0
    unit: str = "unit"
    brand_specified: bool = False
    canonical_barcode: str | None = None
    dietary_warning: str | None = None
    median_cost_nis: float = 0.0
    matches: dict[str, ProductMatch] = Field(default_factory=dict)
    substitutes: dict[str, ProductMatch] = Field(default_factory=dict)
    substitute_options: dict[str, list[ProductMatch]] = Field(default_factory=dict)
    candidates: dict[str, list[ProductMatch]] = Field(default_factory=dict)
    missing_chains: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_reason: str | None = None


class ChainBasketSummary(BaseModel):
    chain: ChainId
    display_name: str
    category: ChainCategory = ChainCategory.SUPERMARKET
    matched_count: int
    missing_count: int
    substitute_count: int = 0
    is_complete: bool = False
    estimated_subtotal_nis: float
    normalized_basket_nis: float | None = None  # Apples-to-apples basket total normalized by price per gram/ml/unit
    imputed_full_basket_nis: float | None = None  # Fair head-to-head total: normalized_basket_nis + median price for missing items
    delivery_fee_nis: float | None = None
    min_order_nis: float | None = None
    min_order_gap_nis: float = 0.0
    free_delivery_threshold_nis: float | None = None
    estimated_total_with_delivery_nis: float | None = None
    imputed_total_with_delivery_nis: float | None = None  # Fair head-to-head delivered total (imputed_full_basket_nis + delivery)
    meets_min_order: bool | None = None
    delivery_fee_source: str | None = None
    best_club_name: str | None = None
    best_club_discount_nis: float | None = None
    best_club_discount_pct: float | None = None
    best_club_offer_title: str | None = None
    best_club_notes: str | None = None
    net_effective_total_nis: float | None = None  # Fair head-to-head delivered total AFTER cached club/voucher discount
    missing_items: list[str] = Field(default_factory=list)
    authenticated: bool = False


class BasketResolution(BaseModel):
    total_items: int
    items: list[ResolvedItem]
    chain_summaries: list[ChainBasketSummary]
    cheapest_complete_chain: str | None = None
    cheapest_delivered_chain: str | None = None
    cheapest_unit_price_chain: str | None = None
    cheapest_apples_to_apples_chain: str | None = None
    dietary_warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    trace_id: str | None = None


class SplitBasketResolution(BaseModel):
    split_produce: bool = True
    total_items: int
    supermarket_items: list[Any] = Field(default_factory=list)
    produce_items: list[Any] = Field(default_factory=list)
    supermarket_basket: BasketResolution | None = None
    produce_basket: BasketResolution | None = None
    produce_below_min_order: bool = False
    fold_suggestion: str | None = None
    notes: list[str] = Field(default_factory=list)
    trace_id: str | None = None


class CartItemRequest(BaseModel):
    sku: str | None = None
    query: str | None = None
    name: str | None = None
    quantity: float = Field(default=1.0, gt=0)
    unit: str = "unit"
    selling_method: str | None = None
    unit_price_nis: float | None = None


class CartLine(BaseModel):
    sku: str
    name: str
    quantity: float
    unit_price_nis: float
    line_total_nis: float
    product_url: str | None = None
    status: str = "added"  # added | planned | unavailable | failed
    note: str | None = None
    query: str | None = None


class CartFillResult(BaseModel):
    chain: ChainId
    display_name: str
    mode: str  # api_synced | browser_handoff | partial_api_sync
    synced_to_store: bool
    lines: list[CartLine] = Field(default_factory=list)
    failed_items: list[str] = Field(default_factory=list)
    estimated_subtotal_nis: float = 0.0
    total_cart_skus: int | None = None
    checkout_url: str
    cart_url: str
    browser_handoff_steps: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    safety_notice: str = "Cart filled/prepared ONLY. Payment/order was NOT submitted."
