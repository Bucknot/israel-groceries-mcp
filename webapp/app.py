from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from groceries_mcp.server import (
    _catalog,
    _instant,
    grocery_cart_clear,
    grocery_cart_fill,
    grocery_cart_get,
    grocery_catalog_match_bulk,
    grocery_catalog_refresh,
    grocery_catalog_search,
    grocery_catalog_status,
    grocery_compare_supermcp,
    grocery_discounts,
    grocery_instant_compare,
    grocery_instant_search,
    grocery_instant_venues,
    grocery_preferences,
    grocery_resolve_basket,
    grocery_search,
    grocery_status,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="Groceries Web",
    version="0.1.0",
    description="Web UI for Israeli multi-chain supermarket & fresh produce basket comparison and cart filling",
)


class ResolveBasketRequest(BaseModel):
    items: list[str | dict[str, Any]] = Field(..., min_length=1)
    chains: list[str] | None = None
    category: str | None = None
    split_produce: bool = True
    channel: Literal["online", "in_store"] = "online"
    apply_discounts: bool = True
    use_memory: bool = True
    check_dietary: bool = True
    allow_private_label: bool = False
    compact: bool = False


class SuperMcpCompareRequest(BaseModel):
    items: list[str | dict[str, Any]] = Field(..., min_length=1)
    city: str = "תל אביב"
    include_club: bool = True
    include_coupon: bool = True
    apply_fid_discounts: bool = True
    allow_private_label: bool = False
    max_plans: int = Field(default=12, ge=1, le=20)
    dedupe_wolt: bool = True


class InstantCompareRequest(BaseModel):
    items: list[str | dict[str, Any]] = Field(..., min_length=1)
    city: str | None = "תל אביב"
    lat: float | None = None
    lon: float | None = None
    wolt_plus: bool = False
    include_wolt_market: bool = True
    include_wolt_chains: bool = True
    include_yango_deli: bool = True
    include_direct_express: bool = True
    include_good_pharm: bool = False
    include_scheduled_benchmark: bool = True
    selected_wolt_slugs: list[str] | None = None
    max_wolt_venues: int = Field(default=6, ge=1, le=12)
    sort_by: Literal["value", "fastest", "coverage", "subtotal"] = "value"
    apply_discounts: bool = True
    allow_private_label: bool = False
    check_dietary: bool = True


class CartFillRequest(BaseModel):
    chain: str
    items: list[dict[str, Any]] = Field(..., min_length=1)
    mode: Literal["replace", "merge"] = "replace"
    save_to_memory: bool = True


class BulkMatchRequest(BaseModel):
    text: str | None = None
    lines: list[str] | None = None
    alts_limit: int = Field(default=4, ge=1, le=8)


class PreferenceUpdateRequest(BaseModel):
    action: Literal["save_item", "set_rule", "delete_item"]
    query: str | None = None
    canonical_barcode: str | None = None
    preferred_brand: str | None = None
    chain_skus: dict[str, dict[str, Any]] | None = None
    notes: str | None = None
    rule_key: str | None = None
    rule_value: Any = None


_bg_refresh_task: asyncio.Task[Any] | None = None


def _maybe_schedule_catalog_refresh() -> None:
    global _bg_refresh_task
    if _catalog.is_stale(max_age_hours=24.0):
        if _bg_refresh_task is None or _bg_refresh_task.done():
            _bg_refresh_task = asyncio.create_task(_catalog.refresh())


@app.on_event("startup")
async def _startup_check_catalog() -> None:
    _maybe_schedule_catalog_refresh()


@app.get("/api/health")
async def api_health() -> dict[str, Any]:
    return {"status": "ok", "service": "groceries-web"}


@app.get("/api/catalog/status")
async def api_catalog_status() -> dict[str, Any]:
    try:
        return await grocery_catalog_status()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/catalog/autocomplete")
async def api_catalog_autocomplete(
    q: str = Query(..., min_length=1, max_length=120),
    limit: int = Query(15, ge=1, le=30),
    include_produce: bool = Query(True),
) -> dict[str, Any]:
    _maybe_schedule_catalog_refresh()
    try:
        return await grocery_catalog_search(query=q, limit=limit, include_produce=include_produce)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/catalog/match_bulk")
async def api_catalog_match_bulk(req: BulkMatchRequest) -> dict[str, Any]:
    raw_lines: list[str] = []
    if req.lines:
        raw_lines.extend(str(x).strip() for x in req.lines if str(x).strip())
    elif req.text:
        raw_lines.extend(line.strip() for line in req.text.splitlines() if line.strip())
    if not raw_lines:
        return {"count": 0, "matches": []}
    try:
        return await grocery_catalog_match_bulk(lines=raw_lines[:80], alts_limit=req.alts_limit)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/catalog/refresh")
async def api_catalog_refresh() -> dict[str, Any]:
    try:
        return await grocery_catalog_refresh()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/status")
async def api_status(
    chains: str | None = Query(None),
    category: str | None = Query(None),
) -> dict[str, Any]:
    chain_list = [c.strip() for c in chains.split(",") if c.strip()] if chains else None
    try:
        return await grocery_status(chains=chain_list, category=category)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/search")
async def api_search(
    query: str = Query(..., min_length=1),
    chains: str | None = Query(None),
    category: str | None = Query(None),
    barcode: str | None = Query(None),
    preferred_brand: str | None = Query(None),
    limit: int = Query(6, ge=1, le=15),
) -> dict[str, Any]:
    chain_list = [c.strip() for c in chains.split(",") if c.strip()] if chains else None
    try:
        return await grocery_search(
            query=query,
            chains=chain_list,
            category=category,
            barcode=barcode,
            preferred_brand=preferred_brand,
            limit=limit,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/basket/resolve")
async def api_resolve_basket(req: ResolveBasketRequest) -> dict[str, Any]:
    try:
        return await grocery_resolve_basket(
            items=req.items,
            chains=req.chains,
            category=req.category,
            split_produce=req.split_produce,
            channel=req.channel,
            apply_discounts=req.apply_discounts,
            use_memory=req.use_memory,
            check_dietary=req.check_dietary,
            allow_private_label=req.allow_private_label,
            compact=req.compact,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/basket/supermcp")
async def api_compare_supermcp(req: SuperMcpCompareRequest) -> dict[str, Any]:
    try:
        return await grocery_compare_supermcp(
            items=req.items,
            city=req.city,
            include_club=req.include_club,
            include_coupon=req.include_coupon,
            apply_fid_discounts=req.apply_fid_discounts,
            allow_private_label=req.allow_private_label,
            max_plans=req.max_plans,
            dedupe_wolt=req.dedupe_wolt,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/instant/venues")
async def api_instant_venues(
    city: str | None = Query("תל אביב"),
    lat: float | None = Query(None),
    lon: float | None = Query(None),
    limit_wolt: int = Query(24, ge=1, le=40),
) -> dict[str, Any]:
    try:
        return await grocery_instant_venues(city=city, lat=lat, lon=lon, limit_wolt=limit_wolt)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/instant/search")
async def api_instant_search(
    query: str = Query(..., min_length=1),
    city: str | None = Query("תל אביב"),
    lat: float | None = Query(None),
    lon: float | None = Query(None),
    max_wolt_venues: int = Query(6, ge=1, le=10),
    preferred_brand: str | None = Query(None),
    limit: int = Query(4, ge=1, le=10),
) -> dict[str, Any]:
    try:
        return await grocery_instant_search(
            query=query,
            city=city,
            lat=lat,
            lon=lon,
            max_wolt_venues=max_wolt_venues,
            preferred_brand=preferred_brand,
            limit_per_venue=limit,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/instant/venue_search")
async def api_instant_venue_search(
    venue_id: str = Query(..., min_length=2),
    query: str = Query(..., min_length=1),
    city: str | None = Query("תל אביב"),
    lat: float | None = Query(None),
    lon: float | None = Query(None),
    limit: int = Query(8, ge=1, le=15),
) -> dict[str, Any]:
    try:
        return await _instant.search_single_venue(
            venue_id=venue_id,
            query=query,
            city=city,
            lat=lat,
            lon=lon,
            limit=limit,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/instant/compare")
async def api_instant_compare(req: InstantCompareRequest) -> dict[str, Any]:
    try:
        return await grocery_instant_compare(
            items=req.items,
            city=req.city,
            lat=req.lat,
            lon=req.lon,
            wolt_plus=req.wolt_plus,
            include_wolt_market=req.include_wolt_market,
            include_wolt_chains=req.include_wolt_chains,
            include_yango_deli=req.include_yango_deli,
            include_direct_express=req.include_direct_express,
            include_good_pharm=req.include_good_pharm,
            include_scheduled_benchmark=req.include_scheduled_benchmark,
            selected_wolt_slugs=req.selected_wolt_slugs,
            max_wolt_venues=req.max_wolt_venues,
            sort_by=req.sort_by,
            apply_discounts=req.apply_discounts,
            allow_private_label=req.allow_private_label,
            check_dietary=req.check_dietary,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/cart/fill")
async def api_cart_fill(req: CartFillRequest) -> dict[str, Any]:
    try:
        return await grocery_cart_fill(
            chain=req.chain,
            items=req.items,
            mode=req.mode,
            save_to_memory=req.save_to_memory,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/cart/{chain}")
async def api_cart_get(chain: str) -> dict[str, Any]:
    try:
        return await grocery_cart_get(chain=chain)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.delete("/api/cart/{chain}")
async def api_cart_clear(chain: str) -> dict[str, Any]:
    try:
        return await grocery_cart_clear(chain=chain)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/preferences")
async def api_preferences_get(
    limit: int = Query(15, ge=1, le=50),
) -> dict[str, Any]:
    try:
        prefs = await grocery_preferences(action="get", limit=50)
        hist = await grocery_preferences(action="history", limit=limit)
        return {
            "rules": prefs.get("rules", {}),
            "saved_items": prefs.get("saved_items", []),
            "history": hist.get("history", []),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/preferences")
async def api_preferences_update(req: PreferenceUpdateRequest) -> dict[str, Any]:
    try:
        return await grocery_preferences(
            action=req.action,
            query=req.query,
            canonical_barcode=req.canonical_barcode,
            preferred_brand=req.preferred_brand,
            chain_skus=req.chain_skus,
            notes=req.notes,
            rule_key=req.rule_key,
            rule_value=req.rule_value,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/discounts")
async def api_discounts_get(
    channel: Literal["online", "in_store"] = Query("online"),
    amount_nis: float = Query(350.0, gt=0),
) -> dict[str, Any]:
    try:
        return await grocery_discounts(action="get", channel=channel, amount_nis=amount_nis)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/discounts/refresh")
async def api_discounts_refresh(
    channel: Literal["online", "in_store"] = Query("online"),
    amount_nis: float = Query(350.0, gt=0),
) -> dict[str, Any]:
    try:
        return await grocery_discounts(action="refresh", channel=channel, amount_nis=amount_nis)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )
