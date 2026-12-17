"""MCPServer stdio server for groceries-mcp: deterministic multi-chain Israeli supermarket cart framework."""

from __future__ import annotations

import asyncio
import math
import re
from typing import Any

from mcp.server.mcpserver import MCPServer

from .adapters import (
    AdonLeonProvider,
    CarmellaProvider,
    CarrefourProvider,
    FreshmarketProvider,
    FreshukProvider,
    HaziHinamProvider,
    MeshekMellerProvider,
    NoyHasadeProvider,
    ProviderRegistry,
    RamiLevyProvider,
    ShookitProvider,
    ShufersalProvider,
    SuperYudaProvider,
    TivTaamProvider,
    TzahileProvider,
    VictoryProvider,
    WoltMarketProvider,
    YochananofProvider,
)
from .catalog import IsraeliCatalog
from .config import GroceriesConfig
from .discounts import CHAIN_FID_QUERIES, DiscountCache
from .instant import InstantComparisonEngine
from .models import CartItemRequest, ChainCategory
from .observability import SpanTimer, TraceLogger, new_trace_id
from .preferences import GroceryMemory
from .security import SessionStore
from .supermcp_client import SuperMcpClient

mcp = MCPServer(
    "groceries-mcp",
    instructions=(
        "Deterministic multi-chain Israeli supermarket catalog, batch basket resolver, household SKU memory, "
        "delivery-fee enrichment (via SuperMCP), and 1-shot cart-filling server "
        "(Rami Levy, Shufersal, Tiv Taam, Wolt Market, Victory, Yohananof, Freshmarket, Super Yuda, "
        "plus Carrefour & Hazi Hinam via SuperMCP official daily feeds). "
        "SAFETY: Tools ONLY search catalogs, resolve baskets, and fill/prepare carts — NEVER submit payment "
        "or place a final order without explicit user confirmation."
    ),
)

_cfg = GroceriesConfig.load()
_tracer = TraceLogger(_cfg.logs_dir)
_sessions = SessionStore(_cfg.sessions_dir)
_memory = GroceryMemory(_cfg.db_path)
_catalog = IsraeliCatalog(_cfg.state_dir / "catalog.db")
_supermcp = SuperMcpClient(
    url=_cfg.supermcp_url,
    enabled=_cfg.supermcp_enabled,
    tracer=_tracer,
)
_discounts = DiscountCache(
    cache_path=_cfg.state_dir / "club_discounts_cache.json",
    fid_api_url=_cfg.fid_api_url,
    ttl_seconds=_cfg.discounts_cache_ttl_seconds,
    enabled=_cfg.fid_discounts_enabled,
    tracer=_tracer,
)
_registry = ProviderRegistry(
    max_concurrency=_cfg.max_concurrency,
    supermcp=_supermcp,
    discounts=_discounts,
    tracer=_tracer,
    default_city=_cfg.default_city,
)
_registry.register(RamiLevyProvider(_cfg, _sessions))
_registry.register(ShufersalProvider(_cfg, _sessions))
_registry.register(TivTaamProvider(_cfg, _sessions))
_registry.register(WoltMarketProvider(_cfg, _sessions))
_registry.register(VictoryProvider(_cfg, _sessions))
_registry.register(YochananofProvider(_cfg, _sessions))
_registry.register(FreshmarketProvider(_cfg, _sessions))
_registry.register(SuperYudaProvider(_cfg, _sessions))
_registry.register(CarrefourProvider(_cfg, _sessions, _supermcp))
_registry.register(HaziHinamProvider(_cfg, _sessions, _supermcp))
# Dedicated Israeli fresh produce chains (ירקות ופירות)
_registry.register(FreshukProvider(_cfg, _sessions))
_registry.register(AdonLeonProvider(_cfg, _sessions))
_registry.register(NoyHasadeProvider(_cfg, _sessions))
_registry.register(MeshekMellerProvider(_cfg, _sessions))
_registry.register(TzahileProvider(_cfg, _sessions))
_registry.register(CarmellaProvider(_cfg, _sessions))
_registry.register(ShookitProvider(_cfg, _sessions))

_instant = InstantComparisonEngine(
    config=_cfg,
    registry=_registry,
    memory=_memory,
    discounts=_discounts,
    tracer=_tracer,
)


@mcp.tool()
async def grocery_status(
    chains: list[str] | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    """Check auth readiness, branch/store context, and API capabilities across supermarket & produce chains in parallel.

    Pass `category="supermarket"` or `category="produce"` to filter by chain category (default: all chains).
    """
    trace_id = new_trace_id()
    timer = SpanTimer()
    _tracer.log("tool.call", trace_id=trace_id, tool="grocery_status", chains=chains, category=category)
    try:
        statuses = await _registry.status_all(chains, category=category)
        out = {
            "default_city": _cfg.default_city,
            "supermcp_enabled": _cfg.supermcp_enabled,
            "trace_id": trace_id,
            "chains": [s.model_dump(exclude_none=True) for s in statuses],
        }
        _tracer.log(
            "tool.result",
            trace_id=trace_id,
            tool="grocery_status",
            duration_ms=timer.elapsed_ms,
            chain_count=len(statuses),
        )
        return out
    except Exception as exc:
        _tracer.log(
            "tool.error",
            trace_id=trace_id,
            tool="grocery_status",
            duration_ms=timer.elapsed_ms,
            error=str(exc)[:240],
        )
        raise


@mcp.tool()
async def grocery_search(
    query: str,
    chains: list[str] | None = None,
    chain: str | None = None,
    category: str | None = None,
    barcode: str | None = None,
    preferred_brand: str | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """Search catalogs across Israeli supermarket & produce chains in parallel (returns exact SKUs, prices, barcodes, and URLs).

    Pass `chain="freshuk"` (or `chains=["freshuk", "adon_leon"]`) or `category="produce"|"supermarket"|"all"`.
    When neither `chain`/`chains` nor `category` is specified, defaults to `category="supermarket"` so regular
    supermarket lookups stay fast unless produce chains are requested.
    """
    trace_id = new_trace_id()
    timer = SpanTimer()
    effective_chains: list[str] | None = None
    if chains or chain:
        merged: list[str] = []
        for c in [*(chains or []), *([chain] if chain else [])]:
            if c and c.strip() and c.strip() not in merged:
                merged.append(c.strip())
        effective_chains = merged or None

    effective_category = category if (category is not None or effective_chains) else ChainCategory.SUPERMARKET.value

    _tracer.log(
        "tool.call",
        trace_id=trace_id,
        tool="grocery_search",
        query=query,
        chains=effective_chains,
        category=effective_category,
        barcode=barcode,
        preferred_brand=preferred_brand,
        limit=limit,
    )
    try:
        search_kwargs: dict[str, Any] = {
            "query": query,
            "chains": effective_chains,
            "barcode": barcode,
            "preferred_brand": preferred_brand,
            "limit": min(max(limit, 1), 15),
            "trace_id": trace_id,
        }
        if effective_category is not None:
            search_kwargs["category"] = effective_category
        results = await _registry.search_all(**search_kwargs)
        out = {
            "query": query,
            "barcode": barcode,
            "trace_id": trace_id,
            "results": {
                ch: [
                    m.model_dump(exclude_none=True, exclude={"extra"})
                    for m in matches
                ]
                for ch, matches in results.items()
            },
        }
        _tracer.log(
            "tool.result",
            trace_id=trace_id,
            tool="grocery_search",
            duration_ms=timer.elapsed_ms,
            counts={ch: len(m) for ch, m in results.items()},
        )
        return out
    except Exception as exc:
        _tracer.log(
            "tool.error",
            trace_id=trace_id,
            tool="grocery_search",
            duration_ms=timer.elapsed_ms,
            error=str(exc)[:240],
        )
        raise


def _compact_candidate(m: Any) -> dict[str, Any]:
    """Minimal candidate representation for LLM semantic judging (~80 bytes each)."""
    d: dict[str, Any] = {
        "sku": m.sku,
        "name": m.name,
        "price_nis": m.price_nis,
        "score": m.match_score,
    }
    if m.unit_price_nis is not None and m.unit_price_base:
        d["unit_price"] = f"{m.unit_price_nis}/{m.unit_price_base}"
    return d


def _serialize_basket_resolution(
    resolution: Any,
    *,
    compact: bool = True,
    detail_chains: list[str] | None = None,
) -> dict[str, Any]:
    """Serialize BasketResolution cleanly; in compact mode keep full summaries for ALL chains,
    lean SKU-ready matches for the top 3 chains (always including authenticated chains), and
    compact top alternatives for uncertain/rejected items so the LLM can act as semantic judge
    without extra search round-trips or endless keyword heuristics.
    """
    if not compact or len(resolution.chain_summaries) <= 2:
        return resolution.model_dump(exclude_none=True)

    keep_chains: list[str] = []
    if detail_chains:
        for c in detail_chains:
            if c and c not in keep_chains:
                keep_chains.append(c)
    else:
        # Always include authenticated chains + top ranked chains (up to 3 total)
        for s in resolution.chain_summaries:
            if s.authenticated and s.chain.value not in keep_chains:
                keep_chains.append(s.chain.value)
        for s in resolution.chain_summaries:
            if len(keep_chains) >= 3:
                break
            if s.matched_count > 0 and s.chain.value not in keep_chains:
                keep_chains.append(s.chain.value)
    keep_set = set(keep_chains)

    compact_items: list[dict[str, Any]] = []
    for it in resolution.items:
        compact_matches: dict[str, Any] = {}
        item_cands = getattr(it, "candidates", None) or {}
        for cid, m in it.matches.items():
            if cid not in keep_set:
                continue
            entry = _compact_candidate(m)
            if m.selling_method != "unit":
                entry["selling_method"] = m.selling_method
            if m.from_memory:
                entry["from_memory"] = True
            # Surface top 2-3 alternatives for non-exact matches so the agent can judge semantically
            if not m.from_memory and m.match_score < 85.0:
                alts = [_compact_candidate(c) for c in item_cands.get(cid, []) if c.sku != m.sku][:3]
                if alts:
                    entry["alts"] = alts
            compact_matches[cid] = entry

        item_dict: dict[str, Any] = {
            "query": it.query,
            "qty": it.quantity,
            "matches": compact_matches,
        }
        if it.brand_specified:
            item_dict["brand_specified"] = True
        if it.dietary_warning:
            item_dict["dietary_warning"] = it.dietary_warning
        if it.needs_clarification:
            item_dict["needs_clarification"] = True
            if it.clarification_reason:
                item_dict["clarification_reason"] = it.clarification_reason
        missing_kept = [c for c in it.missing_chains if c in keep_set]
        if missing_kept:
            item_dict["missing_in_top"] = missing_kept
            # Surface rejected raw candidates for missing items in top chains so the LLM judge can rescue edge cases
            rej: dict[str, list[dict[str, Any]]] = {}
            for cid in missing_kept:
                raw_cands = item_cands.get(cid) or []
                if raw_cands:
                    rej[cid] = [_compact_candidate(c) for c in raw_cands[:3]]
            if rej:
                item_dict["rejected_candidates"] = rej
        compact_items.append(item_dict)

    out: dict[str, Any] = {
        "total_items": resolution.total_items,
        "compact": True,
        "detail_chains": keep_chains,
        "cheapest_apples_to_apples_chain": resolution.cheapest_apples_to_apples_chain,
        "cheapest_delivered_chain": resolution.cheapest_delivered_chain,
        "cheapest_unit_price_chain": resolution.cheapest_unit_price_chain,
        "cheapest_complete_chain": resolution.cheapest_complete_chain,
        "chain_summaries": [s.model_dump(exclude_none=True) for s in resolution.chain_summaries],
        "items": compact_items,
        "notes": resolution.notes,
        "trace_id": resolution.trace_id,
    }
    if resolution.dietary_warnings:
        out["dietary_warnings"] = resolution.dietary_warnings
    return out


@mcp.tool()
async def grocery_resolve_basket(
    items: list[str | dict[str, Any]] | None = None,
    chains: list[str] | None = None,
    category: str | None = None,
    split_produce: bool = True,
    channel: str = "online",
    apply_discounts: bool = True,
    use_memory: bool = True,
    check_dietary: bool = True,
    allow_private_label: bool = True,
    compact: bool = True,
    detail_chains: list[str] | None = None,
) -> dict[str, Any]:
    """Batch-resolve an entire shopping list across chains in ONE parallel call.

    Accepts either free-text strings (`"חלב 3% x2"`) OR structured dicts with exact barcodes
    (`{"query": "חטיף תמר", "barcode": "7290011498887", "quantity": 1}`).
    When `allow_private_label=True` (default), any item without an explicitly mentioned brand (or saved
    `preferred_brand` in household memory) competes brand-agnostically against cheaper store private labels
    and similar brands by unit price — while explicitly branded items stay locked to the exact brand/barcode.

    **Produce Splitting (DEFAULT: `split_produce=True`):**
    Automatically splits all fresh vegetables, fruits, fresh herbs, and fresh mushrooms (even from Staples!)
    into a dedicated `produce_basket` resolved across specialty produce chains
    (Freshuk, Adon Leon, Noy HaSade, Meshek Meller, Tzahile, Carmella, Shookit), while resolving all
    other groceries into `supermarket_basket` across the 10 supermarket chains — in parallel in ONE call.

    **Optional Club Discounts (`apply_discounts=True`):**
    When the local club-discount API is enabled (FID_DISCOUNTS_ENABLED=true), enriches each chain summary with
    cached club/voucher discounts for `channel` (`"online"` or `"in_store"`) and computes
    `net_effective_total_nis`. When disabled, no discounts are applied and totals are shelf/promo prices only.

    Pass `split_produce=False` ONLY when the user explicitly instructs to include fresh vegetables/fruits
    in the regular supermarket cart (or pass explicit `chains=[...]` / `category="produce"|"supermarket"`).
    """
    trace_id = new_trace_id()
    timer = SpanTimer()
    raw_items = list(items or [])
    _tracer.log(
        "tool.call",
        trace_id=trace_id,
        tool="grocery_resolve_basket",
        item_count=len(raw_items),
        items=raw_items,
        chains=chains,
        category=category,
        split_produce=split_produce,
        channel=channel,
        apply_discounts=apply_discounts,
        use_memory=use_memory,
        check_dietary=check_dietary,
        compact=compact,
        detail_chains=detail_chains,
    )
    if not raw_items:
        _tracer.log("tool.result", trace_id=trace_id, tool="grocery_resolve_basket", duration_ms=timer.elapsed_ms, ok=False)
        return {"ok": False, "trace_id": trace_id, "error": "Provide a non-empty items list (e.g. from the household shopping list or the user's message)."}

    try:
        # Dual-basket split mode when split_produce=True and caller didn't pin specific chains/category
        if split_produce and not chains and not category:
            split_res = await _registry.resolve_split_basket(
                raw_items,
                memory=_memory,
                channel=channel,
                apply_discounts=apply_discounts,
                use_memory=use_memory,
                check_dietary=check_dietary,
                allow_private_label=allow_private_label,
                trace_id=trace_id,
            )
            _tracer.log(
                "tool.result",
                trace_id=trace_id,
                tool="grocery_resolve_basket",
                duration_ms=timer.elapsed_ms,
                split_produce=True,
                supermarket_count=len(split_res.supermarket_items),
                produce_count=len(split_res.produce_items),
                produce_below_min_order=split_res.produce_below_min_order,
            )
            out: dict[str, Any] = {
                "split_produce": True,
                "total_items": split_res.total_items,
                "supermarket_item_count": len(split_res.supermarket_items),
                "produce_item_count": len(split_res.produce_items),
                "supermarket_basket": (
                    _serialize_basket_resolution(
                        split_res.supermarket_basket,
                        compact=compact,
                        detail_chains=detail_chains,
                    )
                    if split_res.supermarket_basket
                    else None
                ),
                "produce_basket": (
                    _serialize_basket_resolution(
                        split_res.produce_basket,
                        compact=compact,
                        detail_chains=detail_chains,
                    )
                    if split_res.produce_basket
                    else None
                ),
                "produce_below_min_order": split_res.produce_below_min_order,
                "notes": split_res.notes,
                "trace_id": split_res.trace_id,
            }
            if split_res.fold_suggestion:
                out["fold_suggestion"] = split_res.fold_suggestion
            return out

        effective_category = category if (category is not None or chains) else ChainCategory.SUPERMARKET.value
        resolution = await _registry.resolve_basket(
            raw_items,
            memory=_memory,
            chains=chains,
            category=effective_category,
            channel=channel,
            apply_discounts=apply_discounts,
            use_memory=use_memory,
            check_dietary=check_dietary,
            allow_private_label=allow_private_label,
            trace_id=trace_id,
        )
        _tracer.log(
            "tool.result",
            trace_id=trace_id,
            tool="grocery_resolve_basket",
            duration_ms=timer.elapsed_ms,
            split_produce=False,
            cheapest_apples_to_apples_chain=resolution.cheapest_apples_to_apples_chain,
            cheapest_complete_chain=resolution.cheapest_complete_chain,
            cheapest_delivered_chain=resolution.cheapest_delivered_chain,
            clarification_items=[it.query for it in resolution.items if it.needs_clarification],
        )
        return _serialize_basket_resolution(
            resolution,
            compact=compact,
            detail_chains=detail_chains,
        )
    except Exception as exc:
        _tracer.log(
            "tool.error",
            trace_id=trace_id,
            tool="grocery_resolve_basket",
            duration_ms=timer.elapsed_ms,
            error=str(exc)[:240],
        )
        raise


@mcp.tool()
async def grocery_cart_fill(
    chain: str,
    items: list[dict[str, Any]],
    mode: str = "replace",
    save_to_memory: bool = True,
) -> dict[str, Any]:
    """Fill a supermarket cart in ONE shot (via live API if authenticated, or zero-search browser manifest).

    Modes:
    - mode="replace" (default): replaces the live cart cleanly with ONLY `items` (prevents stale items / duplicate brands from prior sessions).
    - mode="merge": appends `items` onto the existing cart (use ONLY when explicitly adding follow-up items to a cart you just built).

    Each item in `items` accepts: {sku?, query?, name?, quantity?, unit?, selling_method?, unit_price_nis?}.
    If `sku` is omitted, `query` is auto-resolved against the chain's live catalog.
    NEVER submits payment or places an order.
    """
    trace_id = new_trace_id()
    timer = SpanTimer()
    _tracer.log(
        "tool.call",
        trace_id=trace_id,
        tool="grocery_cart_fill",
        chain=chain,
        mode=mode,
        item_count=len(items),
        items=items,
        save_to_memory=save_to_memory,
    )
    try:
        provider = _registry.get(chain)
        specs = [CartItemRequest.model_validate(i) for i in items]
        result = await provider.fill_cart(specs, mode=mode)

        # Record history and learn resolved SKUs into household memory
        _memory.record_cart_fill(
            chain=result.chain.value,
            mode=result.mode,
            subtotal_nis=result.estimated_subtotal_nis,
            items=[ln.model_dump(exclude_none=True) for ln in result.lines],
        )
        if save_to_memory:
            # Map by line.query (not positional zip) so failed items never shift query->SKU mappings
            for ln in result.lines:
                key_query = (ln.query or "").strip()
                if key_query and ln.sku:
                    sku_entry: dict[str, Any] = {
                        "sku": ln.sku,
                        "name": ln.name,
                        "product_url": ln.product_url,
                    }
                    if ln.unit_price_nis > 0:
                        sku_entry["price_nis"] = ln.unit_price_nis
                    _memory.save_item(
                        key_query,
                        chain_skus={result.chain.value: sku_entry},
                    )

        _tracer.log(
            "tool.result",
            trace_id=trace_id,
            tool="grocery_cart_fill",
            duration_ms=timer.elapsed_ms,
            chain=result.chain.value,
            requested_mode=mode,
            mode=result.mode,
            synced_to_store=result.synced_to_store,
            line_count=len(result.lines),
            total_cart_skus=result.total_cart_skus,
            failed_items=result.failed_items,
            estimated_subtotal_nis=result.estimated_subtotal_nis,
            warnings=result.warnings,
        )
        out = result.model_dump(exclude_none=True)
        out["trace_id"] = trace_id
        return out
    except Exception as exc:
        _tracer.log(
            "tool.error",
            trace_id=trace_id,
            tool="grocery_cart_fill",
            duration_ms=timer.elapsed_ms,
            chain=chain,
            error=str(exc)[:240],
        )
        raise


_SHUFERSAL_BROWSER_EXTRACT_JS = (
    "() => {"
    " const arts = document.querySelectorAll('article.miglog-prod');"
    " const items = [];"
    " let netSum = 0;"
    " arts.forEach(a => {"
    "  const sku = a.getAttribute('data-product-code') || '';"
    "  const nameEl = a.querySelector('h3.miglog-prod-name a');"
    "  const name = nameEl ? (nameEl.getAttribute('title') || nameEl.textContent || '').trim() : sku;"
    "  const qty = parseFloat(a.getAttribute('data-entry-qty') || '1') || 1;"
    "  const prizeEl = a.querySelector('.miglog-prod-totalPrize');"
    "  const discEl = a.querySelector('.miglog-prod-totalDiscount');"
    "  const oosEl = a.querySelector('.miglog-notInStock-msg');"
    "  let oos = a.className.toLowerCase().includes('notinstock');"
    "  if (!oos && oosEl) { const cs = window.getComputedStyle(oosEl); oos = cs.display !== 'none' && cs.visibility !== 'hidden' && oosEl.getClientRects().length > 0; }"
    "  const parseNum = (el) => { if (!el) return null; const m = (el.textContent || '').replace(/,/g, '').match(/-?\\d+(?:\\.\\d+)?/); return m ? parseFloat(m[0]) : null; };"
    "  const gross = parseNum(prizeEl);"
    "  const rawDisc = parseNum(discEl);"
    "  const disc = rawDisc !== null ? Math.abs(rawDisc) : 0;"
    "  const net = gross !== null ? +(Math.max(0, gross - disc)).toFixed(2) : null;"
    "  if (net !== null) netSum += net;"
    "  const bc = /^P_(\\d{8,})$/.test(sku) ? sku.slice(2) : null;"
    "  items.push({sku, barcode: bc, name, quantity: qty, gross_total_nis: gross, discount_nis: disc, net_total_nis: net, oos});"
    " });"
    " const totEl = document.querySelector('.miglog-cart-summary-totalprice');"
    " const savEl = document.querySelector('.discountCartBottom, .totalDiscount');"
    " const sumEl = document.querySelector('.content-total, .wrapper-Total, .bottomContent.summary');"
    " const sumTxt = sumEl ? (sumEl.textContent || '') : '';"
    " const incDeliv = sumTxt.includes('כולל דמי משלוח') && !document.querySelector('.notShippingInfo');"
    " const pNum = (el) => { if (!el) return null; const m = (el.textContent || '').replace(/,/g, '').match(/\\d+(?:\\.\\d+)?/); return m ? parseFloat(m[0]) : null; };"
    " const tot = pNum(totEl);"
    " const delivTot = (tot !== null && (incDeliv || tot > netSum + 0.5)) ? tot : null;"
    " return JSON.stringify({items, official_total_with_delivery_nis: delivTot, cart_summary_total_nis: tot, total_savings_nis: pNum(savEl)});"
    "}"
)

_FAST_DIRECT_SUPERMARKET_CHAINS = [
    "rami_levy",
    "shufersal",
    "tiv_taam",
    "wolt_market",
    "victory",
    "yochananof",
    "freshmarket",
    "super_yuda",
]


def _clean_cart_item_query(name: str, *, is_private_label: bool = False) -> str:
    """Expand common Shufersal abbreviated cart titles into clean Hebrew catalog queries."""
    s = " ".join((name or "").strip().split())
    # Expand common Shufersal truncation prefixes/suffixes
    s = re.sub(r"\bחט\.\s*", "חטיף ", s)
    s = re.sub(r"\bט\.\s*", "טעם ", s)
    s = re.sub(r"\s+בד$", "", s)
    s = re.sub(r"\s+ללג?$", " ללא גלוטן", s)
    # Single-word "קקאו" (private-label cocoa powder) matches chocolate biscuits on other chains unless qualified
    if s in ("קקאו", "קקאו טבעי") or (is_private_label and s == "קקאו"):
        s = "אבקת קקאו"
    return s.strip()


@mcp.tool()
async def grocery_compare_supermcp(
    items: list[str | dict[str, Any]],
    city: str = "Tel Aviv",
    include_club: bool = True,
    include_coupon: bool = True,
    apply_fid_discounts: bool = True,
    allow_private_label: bool = True,
    max_plans: int = 10,
    dedupe_wolt: bool = True,
) -> dict[str, Any]:
    """Compare a full shopping list across 32 Israeli online supermarkets via SuperMCP in ONE compact call (~3s).

    - **Never truncated:** compresses SuperMCP's 60KB+ raw response into ~4KB with active promotions,
      multi-buy deals, delivery fees, comparable delivered totals, missing items, and handoff URLs.
    - **Private-label friendly (DEFAULT: `allow_private_label=True`):** keeps exact `gtin` for explicitly
      branded items and vague cart titles, while sending Hebrew `query` for unbranded generic items so
      SuperMCP compares every chain's cheapest private-label equivalents across all 32 chains.
    - **Optional club discounts:** when the local club-discount API is enabled, enriches matching chains with cached club vouchers.
    """
    trace_id = new_trace_id()
    timer = SpanTimer()
    _tracer.log(
        "tool.call",
        trace_id=trace_id,
        tool="grocery_compare_supermcp",
        item_count=len(items or []),
        city=city,
        include_club=include_club,
        include_coupon=include_coupon,
    )
    try:
        async def _get_disc() -> dict[str, Any]:
            if not apply_fid_discounts or not _discounts.enabled:
                return {}
            try:
                return await _discounts.get_snapshot(trace_id=trace_id)
            except Exception:
                return {}

        res, disc_snap = await asyncio.gather(
            _supermcp.compare_basket_compact(
                items,
                city=city,
                include_club=include_club,
                include_coupon=include_coupon,
                allow_private_label=allow_private_label,
                max_plans=min(max(max_plans, 1), 20),
                dedupe_wolt=dedupe_wolt,
                trace_id=trace_id,
            ),
            _get_disc(),
        )
        if res.get("ok") and res.get("plans"):
            for plan in res["plans"]:
                if disc_snap:
                    cid = plan.get("canonical_chain")
                    base_amt = plan.get("items_comparable_subtotal_nis") or plan.get("items_subtotal_nis")
                    deliv_tot = plan.get("delivered_comparable_total_nis")
                    if cid and isinstance(base_amt, (int, float)) and base_amt > 0:
                        q = _discounts.best_quote_from_snapshot(
                            disc_snap,
                            cid,
                            purchase_amount_nis=float(base_amt),
                            channel="online",
                        )
                        if q is not None:
                            plan["best_club_name"] = q.club_name
                            plan["best_club_discount_nis"] = q.discount_nis
                            plan["best_club_offer_title"] = q.title
                            if isinstance(deliv_tot, (int, float)) and q.discount_nis > 0:
                                plan["net_after_club_nis"] = round(max(0.0, float(deliv_tot) - q.discount_nis), 2)
                req_n = int(plan.get("requested_lines") or len(items) or 0)
                priced_n = int(plan.get("priced_lines") or 0)
                miss_list = plan.get("missing_items") or []
                miss_cnt = max(0, req_n - priced_n, len(miss_list))
                plan["missing_count"] = miss_cnt
                plan["is_complete"] = (miss_cnt == 0 and priced_n > 0)

            def _smcp_sort_key(p: dict[str, Any]) -> tuple[Any, ...]:
                priced_n = int(p.get("priced_lines") or 0)
                miss_cnt = int(p.get("missing_count") or 0)
                below_min = (p.get("meets_minimum") is False)
                sub = float(p.get("items_subtotal_nis") or 0.0)
                min_ord = float(p.get("minimum_order_nis") or 0.0)
                gap = max(0.0, min_ord - sub) if below_min else 0.0
                if priced_n == 0:
                    tier = 4
                elif miss_cnt == 0:
                    if not below_min:
                        tier = 0
                    elif gap <= max(60.0, sub * 0.5):
                        tier = 1
                    else:
                        tier = 3
                else:
                    tier = 2 if not below_min else 3
                net = p.get("net_after_club_nis")
                if not isinstance(net, (int, float)):
                    net = p.get("delivered_comparable_total_nis")
                if not isinstance(net, (int, float)):
                    net = p.get("items_subtotal_nis")
                return (tier, miss_cnt, float(net) if isinstance(net, (int, float)) else 1e9)

            res["plans"].sort(key=_smcp_sort_key)
        res["trace_id"] = trace_id
        _tracer.log(
            "tool.result",
            trace_id=trace_id,
            tool="grocery_compare_supermcp",
            duration_ms=timer.elapsed_ms,
            plan_count=len(res.get("plans") or []),
        )
        return res
    except Exception as exc:
        _tracer.log(
            "tool.error",
            trace_id=trace_id,
            tool="grocery_compare_supermcp",
            duration_ms=timer.elapsed_ms,
            error=str(exc)[:240],
        )
        raise


@mcp.tool()
async def grocery_audit_cart(
    source_chain: str = "shufersal",
    items: list[dict[str, Any]] | None = None,
    official_total_with_delivery_nis: float | None = None,
    total_savings_nis: float | None = None,
    delivery_fee_nis: float | None = None,
    city: str = "Tel Aviv",
    compare_chains: list[str] | None = None,
    include_supermcp: bool = True,
    apply_discounts: bool = True,
    allow_private_label: bool = True,
    max_fill_chains: int = 2,
) -> dict[str, Any]:
    """One-shot audit of a pre-built supermarket cart: checks if it's truly cheapest (incl. promos & delivery).

    Use this whenever the user built a cart on a store site (e.g. Shufersal) and asks
    "is this the cheapest option? If not, fill a cheaper site."

    1. If `items` is omitted, reads the live cart via `source_chain`'s `get_cart()` automatically.
       If the stored session expired/empty, returns `needs_browser_cart: true` with a 1-call
       `browser_extract_js` snippet to extract all items + promo-inclusive totals from the open browser tab.
    2. Runs live catalog resolution across the fast direct-API supermarket chains IN PARALLEL
       with SuperMCP's 32-chain promo-inclusive delivery optimizer (zero truncation!).
       - When `allow_private_label=True` (default): explicitly branded items (or household `preferred_brand`
         items) stay locked to their exact brand/barcode, while unbranded generic items freely compare
         cheaper private-label / equivalent store brands (surfaced transparently in `similar_brand_swaps`).
    3. Compares every competitor apples-to-apples against the cart's REAL promo-inclusive delivered total,
       accounting for missing items + 2nd delivery fee if splitting is required, plus cached club vouchers.
    4. Returns a deterministic `verdict` (`keep_current_cart` vs `switch_recommended`) and ready-to-pass
       `fill_items` for 1-shot `grocery_cart_fill` if switching genuinely saves money.
    """
    from .adapters.base import (
        barcodes_equal,
        classify_basket_items,
        compute_unit_price,
        detect_specified_brand,
        infer_barcode_from_shufersal_sku,
        is_store_private_label_barcode,
    )
    from .parser import parse_grocery_line

    trace_id = new_trace_id()
    timer = SpanTimer()
    src_cid = source_chain.strip().lower()
    _tracer.log(
        "tool.call",
        trace_id=trace_id,
        tool="grocery_audit_cart",
        source_chain=src_cid,
        provided_items=len(items) if items else 0,
        official_total_with_delivery_nis=official_total_with_delivery_nis,
        include_supermcp=include_supermcp,
    )

    try:
        src_provider = _registry.get(src_cid)
        cart_items: list[dict[str, Any]] = list(items or [])
        cart_meta: dict[str, Any] = {}

        if not cart_items:
            cart_meta = await src_provider.get_cart()
            cart_items = list(cart_meta.get("items") or [])
            if official_total_with_delivery_nis is None and cart_meta.get("official_total_with_delivery_nis") is not None:
                official_total_with_delivery_nis = float(cart_meta["official_total_with_delivery_nis"])
            if total_savings_nis is None and cart_meta.get("total_savings_nis") is not None:
                total_savings_nis = float(cart_meta["total_savings_nis"])
            if delivery_fee_nis is None and cart_meta.get("inferred_delivery_fee_nis") is not None:
                delivery_fee_nis = float(cart_meta["inferred_delivery_fee_nis"])

        if not cart_items:
            out_need: dict[str, Any] = {
                "ok": False,
                "needs_browser_cart": True,
                "source_chain": src_cid,
                "cart_url": cart_meta.get("cart_url") or "https://www.shufersal.co.il/online/he",
                "session_likely_expired": bool(cart_meta.get("session_likely_expired")),
                "message": cart_meta.get("message")
                or f"No live items returned from {src_cid} API cart. Extract the cart from the logged-in browser tab in 1 evaluate call and re-call grocery_audit_cart(source_chain='{src_cid}', items=..., official_total_with_delivery_nis=..., total_savings_nis=...).",
                "trace_id": trace_id,
            }
            if src_cid == "shufersal":
                out_need["browser_extract_js"] = _SHUFERSAL_BROWSER_EXTRACT_JS
            return out_need

        # Normalize source cart items & compute exact source baseline
        norm_source: list[dict[str, Any]] = []
        structured_for_resolve: list[dict[str, Any]] = []
        goods_gross = 0.0
        goods_disc = 0.0
        goods_net_lines = 0.0
        only_total_nis_passed = True
        oos_items: list[str] = []

        for raw in cart_items:
            sku = str(raw.get("sku") or raw.get("code") or "").strip()
            name = str(raw.get("name") or raw.get("query") or sku).strip()
            try:
                qty = float(raw.get("quantity") or raw.get("qty") or 1.0)
            except (TypeError, ValueError):
                qty = 1.0
            if qty <= 0:
                qty = 1.0

            selling_method = str(raw.get("selling_method") or "unit")
            bc = str(raw.get("barcode") or raw.get("gtin") or "").strip() or None
            if not bc:
                bc = infer_barcode_from_shufersal_sku(sku, selling_method=selling_method)
            priv_owner = is_store_private_label_barcode(bc)

            disc_raw = raw.get("discount_nis")
            disc_val = round(abs(float(disc_raw)), 2) if disc_raw is not None else 0.0
            net_raw = raw.get("net_total_nis")
            if raw.get("gross_total_nis") is not None or net_raw is not None or disc_raw is not None:
                only_total_nis_passed = False

            gross_raw = raw.get("gross_total_nis")
            if gross_raw is None and net_raw is not None:
                gross_raw = float(net_raw) + disc_val
            if gross_raw is None:
                gross_raw = raw.get("total_nis")
            if gross_raw is None and raw.get("unit_price_nis") is not None:
                gross_raw = float(raw["unit_price_nis"]) * qty
            gross_val = round(float(gross_raw), 2) if gross_raw is not None else 0.0

            net_val = round(float(net_raw), 2) if net_raw is not None else round(max(0.0, gross_val - disc_val), 2)

            if raw.get("oos") is True:
                oos_items.append(name)

            goods_gross += gross_val
            goods_disc += disc_val
            goods_net_lines += net_val

            clean_query = _clean_cart_item_query(name, is_private_label=bool(priv_owner))
            # Inherit saved household `preferred_brand` (e.g. 'גבינה צהובה' -> 'עמק') when title omits brand
            mem_pref_brand = (
                _memory.lookup_preferred_brand(clean_query)
                if not detect_specified_brand(clean_query)
                else None
            )
            parsed_src = parse_grocery_line(clean_query)
            norm_q_key = " ".join((parsed_src.query or clean_query).lower().split())
            norm_source.append(
                {
                    "sku": sku,
                    "barcode": bc,
                    "is_private_label": bool(priv_owner),
                    "name": name,
                    "clean_query": clean_query,
                    "norm_q_key": norm_q_key,
                    "preferred_brand": mem_pref_brand,
                    "selling_method": selling_method,
                    "quantity": qty,
                    "gross_total_nis": gross_val,
                    "discount_nis": disc_val,
                    "net_total_nis": net_val,
                }
            )
            resolve_entry: dict[str, Any] = {
                "query": clean_query,
                "barcode": bc,
                "sku": sku,
                "quantity": qty,
            }
            if mem_pref_brand:
                resolve_entry["preferred_brand"] = mem_pref_brand
            structured_for_resolve.append(resolve_entry)

        goods_gross = round(goods_gross, 2)
        goods_disc = round(goods_disc, 2)
        goods_net_lines = round(goods_net_lines, 2)
        effective_savings = round(float(total_savings_nis), 2) if total_savings_nis is not None else goods_disc
        # Guard against double-subtracting `total_savings_nis` if caller passed already-net `total_nis` lines
        if (
            only_total_nis_passed
            and total_savings_nis is not None
            and effective_savings > 0
            and official_total_with_delivery_nis is not None
            and 0.0 <= round(float(official_total_with_delivery_nis) - goods_gross, 2) <= 80.0
            and round(float(official_total_with_delivery_nis) - max(0.0, goods_gross - effective_savings), 2) > 80.0
        ):
            goods_net = goods_gross
            goods_gross = round(goods_net + effective_savings, 2)
        elif total_savings_nis is not None:
            goods_net = round(max(0.0, goods_gross - effective_savings), 2)
        else:
            goods_net = goods_net_lines

        # Determine live chains to resolve: skip src_cid (we already have the live cart!) and skip
        # slow per-item Carrefour/HaziHinam RPCs when SuperMCP batch runs in parallel.
        if compare_chains:
            live_chains = [c for c in compare_chains if c.strip().lower() != src_cid]
        elif include_supermcp:
            live_chains = [c for c in _FAST_DIRECT_SUPERMARKET_CHAINS if c != src_cid]
        else:
            live_chains = [
                p.chain_id.value
                for p in _registry.selected(category=ChainCategory.SUPERMARKET)
                if p.chain_id.value != src_cid
            ]

        async def _run_live() -> Any:
            return await _registry.resolve_basket(
                structured_for_resolve,
                memory=_memory,
                chains=live_chains,
                category=ChainCategory.SUPERMARKET,
                channel="online",
                apply_discounts=apply_discounts,
                use_memory=True,
                check_dietary=True,
                allow_private_label=allow_private_label,
                trace_id=trace_id,
            )

        async def _run_supermcp() -> dict[str, Any] | None:
            if not include_supermcp or not _supermcp.enabled:
                return None
            try:
                return await _supermcp.compare_basket_compact(
                    structured_for_resolve,
                    city=city,
                    include_club=True,
                    include_coupon=True,
                    allow_private_label=allow_private_label,
                    max_plans=10,
                    dedupe_wolt=True,
                    trace_id=trace_id,
                )
            except Exception as exc:
                return {"ok": False, "error": str(exc)[:180], "plans": []}

        async def _run_disc() -> dict[str, Any]:
            if not apply_discounts or not _discounts.enabled:
                return {}
            try:
                return await _discounts.get_snapshot(trace_id=trace_id)
            except Exception:
                return {}

        async def _run_src_deliv() -> dict[str, Any]:
            if not _supermcp.enabled:
                return {}
            try:
                return await _supermcp.get_delivery_terms(city=city, trace_id=trace_id)
            except Exception:
                return {}

        live_res, smcp_res, disc_snap, src_deliv_terms = await asyncio.gather(
            _run_live(), _run_supermcp(), _run_disc(), _run_src_deliv()
        )

        # Finalize source delivery fee & delivered official total (never mistake an undelivered
        # pre-slot subtotal `official_total == goods_net` for 0 NIS delivery unless confirmed free!).
        src_dt = src_deliv_terms.get(src_cid)
        default_src_fee = (
            float(src_dt.delivery_fee_nis)
            if (src_dt is not None and src_dt.delivery_fee_nis is not None)
            else 35.9
        )
        if (
            src_dt is not None
            and src_dt.free_delivery_threshold_nis is not None
            and goods_net >= src_dt.free_delivery_threshold_nis
        ):
            default_src_fee = 0.0

        if delivery_fee_nis is None:
            if official_total_with_delivery_nis is not None:
                diff = round(float(official_total_with_delivery_nis) - goods_net, 2)
                if 0.0 < diff <= 80.0:
                    delivery_fee_nis = diff
                elif diff == 0.0 and (
                    cart_meta.get("inferred_delivery_fee_nis") == 0.0 or default_src_fee == 0.0
                ):
                    delivery_fee_nis = 0.0
                else:
                    delivery_fee_nis = round(default_src_fee, 2)
                    if diff == 0.0:
                        official_total_with_delivery_nis = round(goods_net + delivery_fee_nis, 2)
            else:
                delivery_fee_nis = round(default_src_fee, 2)
        else:
            delivery_fee_nis = round(float(delivery_fee_nis), 2)

        if official_total_with_delivery_nis is None:
            official_total_with_delivery_nis = round(goods_net + delivery_fee_nis, 2)
        else:
            official_total_with_delivery_nis = round(float(official_total_with_delivery_nis), 2)

        # Index SuperMCP plans by canonical chain (and enrich SuperMCP plans with club vouchers)
        smcp_by_chain: dict[str, dict[str, Any]] = {}
        if isinstance(smcp_res, dict) and smcp_res.get("ok"):
            for pl in smcp_res.get("plans") or []:
                cc = pl.get("canonical_chain")
                base_amt = pl.get("items_comparable_subtotal_nis") or pl.get("items_subtotal_nis")
                deliv_tot = pl.get("delivered_comparable_total_nis")
                if disc_snap and cc and isinstance(base_amt, (int, float)) and base_amt > 0:
                    pq = _discounts.best_quote_from_snapshot(
                        disc_snap, cc, purchase_amount_nis=float(base_amt), channel="online"
                    )
                    if pq is not None and pq.discount_nis > 0 and isinstance(deliv_tot, (int, float)):
                        pl["best_club_name"] = pq.club_name
                        pl["best_club_discount_nis"] = pq.discount_nis
                        pl["net_after_club_nis"] = round(max(0.0, float(deliv_tot) - pq.discount_nis), 2)
                if cc and cc not in smcp_by_chain:
                    smcp_by_chain[cc] = pl

        # Source cart club voucher quote
        src_club_quote = (
            _discounts.best_quote_from_snapshot(disc_snap, src_cid, purchase_amount_nis=goods_net, channel="online")
            if disc_snap
            else None
        )
        src_club_disc = src_club_quote.discount_nis if src_club_quote else 0.0
        src_after_club = round(max(0.0, official_total_with_delivery_nis - src_club_disc), 2)

        # Align resolved items deterministically to source items using the exact same parsed-query + raw/barcode keys
        # that `resolve_basket` used (never collide on post-hoc competitor canonical_barcode or shifted dedup indices).
        resolved_by_pair: dict[tuple[str, str], Any] = {}
        resolved_by_query: dict[str, Any] = {}
        for r_it in live_res.items:
            k_q = " ".join((r_it.query or "").lower().split())
            k_raw = str(r_it.raw or "").strip()
            if k_q:
                if (k_q, k_raw) not in resolved_by_pair:
                    resolved_by_pair[(k_q, k_raw)] = r_it
                if k_q not in resolved_by_query:
                    resolved_by_query[k_q] = r_it

        def _infer_source_pack(src_it: dict[str, Any], res_it: Any) -> tuple[str | None, float | None]:
            """Return exact (unit_price_base, pack_size_base) ONLY when known from source title or exact barcode.

            Never guess source pack size from cross-chain medians (a private-label item with unknown size
            must keep the user's cart quantity rather than risking halving/doubling qty from noisy medians).
            """
            unit_net = max(0.01, float(src_it["net_total_nis"]) / max(1.0, float(src_it["quantity"])))
            _, b_name, p_name, _ = compute_unit_price(unit_net, name=src_it["name"])
            if b_name and p_name and p_name > 0:
                return b_name, p_name
            if res_it is None or not src_it["barcode"]:
                return None, None
            all_cands: list[Any] = list(res_it.matches.values())
            for clist in (getattr(res_it, "candidates", None) or {}).values():
                all_cands.extend(clist)
            for c in all_cands:
                if barcodes_equal(src_it["barcode"], c.barcode) and c.unit_price_base and c.pack_size_base and c.pack_size_base > 0:
                    return c.unit_price_base, float(c.pack_size_base)
            return None, None

        source_packs: list[tuple[str | None, float | None]] = []
        aligned_resolved: list[Any] = []
        for idx, src_item in enumerate(norm_source):
            q_key = src_item["norm_q_key"]
            res_item = (
                resolved_by_pair.get((q_key, src_item["clean_query"]))
                or resolved_by_query.get(q_key)
                or (live_res.items[idx] if len(live_res.items) == len(norm_source) else None)
            )
            aligned_resolved.append(res_item)
            source_packs.append(_infer_source_pack(src_item, res_item))

        competitor_reports: list[dict[str, Any]] = []
        fill_payloads: dict[str, list[dict[str, Any]]] = {}
        judge_payloads: dict[str, list[dict[str, Any]]] = {}

        for summary in live_res.chain_summaries:
            cid = summary.chain.value
            if cid == src_cid:
                continue

            same_comp_total = 0.0
            same_src_net_total = 0.0
            missing_src_net_total = 0.0
            matched_cnt = 0
            missing_detail: list[dict[str, Any]] = []
            similar_brand_swaps: list[dict[str, Any]] = []
            unverified_subs: list[dict[str, Any]] = []
            fill_items: list[dict[str, Any]] = []
            judge_items: list[dict[str, Any]] = []

            for src_item, res_item, (ref_base, ref_pack) in zip(norm_source, aligned_resolved, source_packs):
                m = res_item.matches.get(cid) if res_item is not None else None
                raw_cands = ((getattr(res_item, "candidates", None) or {}).get(cid) or []) if res_item is not None else []
                if m is not None:
                    is_exact_bc = barcodes_equal(src_item["barcode"], m.barcode)
                    eff_qty = float(src_item["quantity"])
                    pack_note: str | None = None

                    # Pack-size-aware quantity & Tier-1 pack selection so bulk 2x packs (e.g. 300g vs 150g cocoa)
                    # don't falsely penalize a competitor and half-size packs (500g vs 1kg) don't fake a saving.
                    if (
                        not is_exact_bc
                        and ref_base
                        and ref_pack
                        and ref_pack > 0
                        and src_item["selling_method"] != "weight"
                        and m.selling_method != "weight"
                    ):
                        target_amt = ref_pack * float(src_item["quantity"])

                        def _packs_for(cand: Any, min_ratio: float = 0.75) -> float:
                            if cand.unit_price_base == ref_base and cand.pack_size_base and cand.pack_size_base > 0:
                                return float(max(1, int(math.ceil((target_amt * min_ratio) / float(cand.pack_size_base)))))
                            return float(src_item["quantity"])

                        m_qty = _packs_for(m, 0.75)
                        if (
                            m.unit_price_base == ref_base
                            and m.pack_size_base
                            and (float(m.pack_size_base) * m_qty) > target_amt * 1.45
                            and raw_cands
                        ):
                            best_cand = m
                            best_qty = m_qty
                            best_cost = round(m.price_nis * m_qty, 2)
                            for alt in raw_cands:
                                if (
                                    alt.available
                                    and alt.match_score >= 70.0
                                    and alt.unit_price_base == ref_base
                                    and alt.pack_size_base
                                    and alt.pack_size_base > 0
                                ):
                                    alt_qty = _packs_for(alt, 0.90)
                                    alt_cost = round(alt.price_nis * alt_qty, 2)
                                    if alt_cost < best_cost:
                                        best_cand = alt
                                        best_qty = alt_qty
                                        best_cost = alt_cost
                            m = best_cand
                            eff_qty = best_qty
                            is_exact_bc = barcodes_equal(src_item["barcode"], m.barcode)
                        else:
                            eff_qty = m_qty

                        if m.unit_price_base == ref_base and m.pack_size_base and m.pack_size_base > 0:
                            comp_amt = float(m.pack_size_base) * eff_qty
                            if abs(comp_amt - target_amt) / target_amt > 0.20:
                                pack_note = f"{comp_amt:g} vs {target_amt:g} ({ref_base})"

                    matched_cnt += 1
                    line_comp = round(m.price_nis * eff_qty, 2)
                    same_comp_total += line_comp
                    same_src_net_total += src_item["net_total_nis"]

                    if not is_exact_bc and raw_cands:
                        # Surface top 3-4 candidates for ANY non-exact-barcode item so the LLM judge can
                        # verify private-label equivalence or pick a better candidate without extra searches!
                        j_entry: dict[str, Any] = {
                            "source_name": src_item["name"],
                            "source_net_nis": src_item["net_total_nis"],
                            "qty": eff_qty,
                            "picked_sku": m.sku,
                            "picked_name": m.name,
                            "candidates": [_compact_candidate(c) for c in raw_cands[:4]],
                        }
                        if eff_qty != src_item["quantity"]:
                            j_entry["source_qty"] = src_item["quantity"]
                        if pack_note:
                            j_entry["pack_note"] = pack_note
                        judge_items.append(j_entry)
                    if (
                        not is_exact_bc
                        and m.match_score >= 70.0
                        and allow_private_label
                        and not (res_item.brand_specified if res_item is not None else False)
                    ):
                        swap_entry: dict[str, Any] = {
                            "source_name": src_item["name"],
                            "matched_name": m.name,
                            "source_net_nis": src_item["net_total_nis"],
                            "competitor_line_nis": line_comp,
                            "saved_nis": round(src_item["net_total_nis"] - line_comp, 2),
                        }
                        if eff_qty != src_item["quantity"]:
                            swap_entry["adjusted_qty"] = eff_qty
                        if pack_note:
                            swap_entry["pack_note"] = pack_note
                        similar_brand_swaps.append(swap_entry)
                    elif (
                        not src_item["is_private_label"]
                        and not is_exact_bc
                        and m.match_score < 65.0
                    ):
                        unverified_subs.append(
                            {
                                "source_name": src_item["name"],
                                "matched_name": m.name,
                                "score": m.match_score,
                                "price_nis": m.price_nis,
                            }
                        )
                    fill_items.append(
                        {
                            "query": src_item["name"],
                            "sku": m.sku,
                            "name": m.name,
                            "quantity": eff_qty,
                            "unit_price_nis": m.price_nis,
                        }
                    )
                else:
                    missing_src_net_total += src_item["net_total_nis"]
                    missing_detail.append(
                        {
                            "name": src_item["name"],
                            "qty": src_item["quantity"],
                            "source_net_nis": src_item["net_total_nis"],
                        }
                    )
                    if raw_cands:
                        judge_items.append(
                            {
                                "source_name": src_item["name"],
                                "source_net_nis": src_item["net_total_nis"],
                                "qty": src_item["quantity"],
                                "picked_sku": None,
                                "candidates": [_compact_candidate(c) for c in raw_cands[:3]],
                            }
                        )

            same_comp_total = round(same_comp_total, 2)
            same_src_net_total = round(same_src_net_total, 2)
            missing_src_net_total = round(missing_src_net_total, 2)
            same_delta = round(same_comp_total - same_src_net_total, 2)  # negative = competitor cheaper on shared items

            comp_deliv = summary.delivery_fee_nis if summary.delivery_fee_nis is not None else 35.9
            if summary.free_delivery_threshold_nis is not None and same_comp_total >= summary.free_delivery_threshold_nis:
                comp_deliv = 0.0
            comp_deliv = round(float(comp_deliv), 2)
            meets_min = (
                (same_comp_total >= summary.min_order_nis)
                if (summary.min_order_nis is not None and matched_cnt > 0)
                else summary.meets_min_order
            )

            if not missing_detail:
                single_order_deliv: float | None = round(same_comp_total + comp_deliv, 2)
                split_with_src: float | None = None
                effective_full = single_order_deliv
            else:
                single_order_deliv = None
                split_with_src = round(same_comp_total + comp_deliv + missing_src_net_total + delivery_fee_nis, 2)
                effective_full = split_with_src

            # Compute club discount on actual competitor goods subtotal (not inflated imputed total!)
            comp_club_quote = (
                _discounts.best_quote_from_snapshot(
                    disc_snap, cid, purchase_amount_nis=same_comp_total, channel="online"
                )
                if disc_snap and same_comp_total > 0
                else None
            )
            comp_club_disc = comp_club_quote.discount_nis if comp_club_quote else 0.0
            effective_after_club = round(max(0.0, effective_full - comp_club_disc), 2)
            savings_vs_source = round(official_total_with_delivery_nis - effective_full, 2)
            savings_after_club = round(src_after_club - effective_after_club, 2)

            entry: dict[str, Any] = {
                "chain": cid,
                "display_name": summary.display_name,
                "authenticated": summary.authenticated,
                "matched_count": matched_cnt,
                "total_items": len(norm_source),
                "missing_count": len(missing_detail),
                "same_items_competitor_nis": same_comp_total,
                "same_items_source_net_nis": same_src_net_total,
                "same_items_delta_nis": same_delta,
                "missing_items_source_net_nis": missing_src_net_total,
                "delivery_fee_nis": comp_deliv,
                "delivery_fee_source": summary.delivery_fee_source,
                "meets_min_order": meets_min,
                "single_order_delivered_nis": single_order_deliv,
                "split_with_source_delivered_nis": split_with_src,
                "effective_full_delivered_nis": effective_full,
                "savings_vs_source_nis": savings_vs_source,
                "effective_after_club_nis": effective_after_club,
                "savings_vs_source_after_club_nis": savings_after_club,
            }
            if comp_club_quote:
                entry["best_club_name"] = comp_club_quote.club_name
                entry["best_club_discount_nis"] = comp_club_disc
                entry["best_club_offer_title"] = comp_club_quote.title
            if missing_detail:
                entry["missing_items"] = missing_detail
            if similar_brand_swaps:
                entry["similar_brand_swaps"] = similar_brand_swaps
            if unverified_subs:
                entry["unverified_substitutions"] = unverified_subs
            smcp_p = smcp_by_chain.get(cid)
            if smcp_p:
                entry["supermcp_promo_count"] = smcp_p.get("promo_count", 0)
                entry["supermcp_promo_savings_nis"] = smcp_p.get("promo_savings_nis", 0.0)
                entry["supermcp_delivered_comparable_nis"] = smcp_p.get("delivered_comparable_total_nis")
                if smcp_p.get("active_promos"):
                    entry["supermcp_active_promos"] = smcp_p["active_promos"]

            competitor_reports.append(entry)
            fill_payloads[cid] = fill_items
            judge_payloads[cid] = judge_items

        # Rank competitors by net after-club full delivered total when discounts are enabled
        competitor_reports.sort(
            key=lambda r: (
                r["effective_after_club_nis"] if apply_discounts else r["effective_full_delivered_nis"],
                r["effective_full_delivered_nis"],
                r["missing_count"],
                r["same_items_delta_nis"],
            )
        )

        # Keep ready-to-fill payloads & non-exact candidate sets only for top max_fill_chains to stay compact
        top_fill: dict[str, list[dict[str, Any]]] = {}
        top_judge: dict[str, list[dict[str, Any]]] = {}
        for rep in competitor_reports[: max(1, max_fill_chains)]:
            cid = rep["chain"]
            if fill_payloads.get(cid):
                top_fill[cid] = fill_payloads[cid]
            if judge_payloads.get(cid):
                top_judge[cid] = judge_payloads[cid]

        # Deterministic verdict: recommend switching ONLY when a competitor beats the real delivered total
        # (after applicable club vouchers when apply_discounts=True) by at least 10 NIS and meets minimum order.
        best_comp = competitor_reports[0] if competitor_reports else None
        switch_threshold_nis = 10.0
        best_net_savings = (
            (best_comp["savings_vs_source_after_club_nis"] if apply_discounts else best_comp["savings_vs_source_nis"])
            if best_comp is not None
            else 0.0
        )
        if (
            best_comp is not None
            and best_net_savings >= switch_threshold_nis
            and best_comp.get("meets_min_order") is not False
        ):
            src_cmp_tot = src_after_club if apply_discounts else official_total_with_delivery_nis
            comp_cmp_tot = best_comp["effective_after_club_nis"] if apply_discounts else best_comp["effective_full_delivered_nis"]
            verdict = {
                "action": "switch_recommended",
                "winning_chain": best_comp["chain"],
                "winning_display_name": best_comp["display_name"],
                "estimated_savings_nis": best_comp["savings_vs_source_nis"],
                "estimated_savings_after_club_nis": best_comp["savings_vs_source_after_club_nis"],
                "authenticated": best_comp["authenticated"],
                "reason": (
                    f"{best_comp['display_name']} saves ~{best_net_savings:.2f} ₪ "
                    f"({best_comp['matched_count']}/{best_comp['total_items']} matched, "
                    f"effective delivered total {comp_cmp_tot:.2f} ₪ vs "
                    f"{src_cmp_tot:.2f} ₪ at {src_provider.display_name})."
                ),
            }
        else:
            verdict = {
                "action": "keep_current_cart",
                "winning_chain": src_cid,
                "winning_display_name": src_provider.display_name,
                "best_competitor": best_comp["chain"] if best_comp else None,
                "best_competitor_savings_nis": best_comp["savings_vs_source_nis"] if best_comp else 0.0,
                "best_competitor_savings_after_club_nis": best_comp["savings_vs_source_after_club_nis"] if best_comp else 0.0,
                "reason": (
                    f"Keep your current {src_provider.display_name} cart ({official_total_with_delivery_nis:.2f} ₪ "
                    f"delivered incl. {effective_savings:.2f} ₪ in-cart promos"
                    + (f", {src_after_club:.2f} ₪ after club voucher" if src_club_disc > 0 else "")
                    + "). No competitor beats the full delivered basket once missing items, club vouchers & delivery fees are accounted for."
                ),
            }

        # Check if any 32-chain SuperMCP complete plan (with multi-buy daily-feed promos) beats the source cart
        if isinstance(smcp_res, dict) and smcp_res.get("ok"):
            src_cmp_tot = src_after_club if apply_discounts else official_total_with_delivery_nis
            for pl in smcp_res.get("plans") or []:
                if pl.get("canonical_chain") == src_cid or pl.get("meets_minimum") is False:
                    continue
                req_l = int(pl.get("requested_lines") or 0)
                prc_l = int(pl.get("priced_lines") or 0)
                pl_tot = pl.get("net_after_club_nis") if apply_discounts and pl.get("net_after_club_nis") is not None else pl.get("delivered_comparable_total_nis")
                if req_l > 0 and prc_l >= max(1, int(req_l * 0.90)) and isinstance(pl_tot, (int, float)) and (src_cmp_tot - float(pl_tot)) >= switch_threshold_nis:
                    verdict["supermcp_promo_leader"] = {
                        "service_slug": pl.get("service_slug"),
                        "chain_name": pl.get("chain_name"),
                        "canonical_chain": pl.get("canonical_chain"),
                        "priced_lines": prc_l,
                        "requested_lines": req_l,
                        "effective_total_nis": round(float(pl_tot), 2),
                        "promo_savings_nis": pl.get("promo_savings_nis", 0.0),
                        "potential_savings_vs_source_nis": round(src_cmp_tot - float(pl_tot), 2),
                    }
                    break

        _, fresh_produce_in_cart = classify_basket_items([x["clean_query"] for x in norm_source])
        source_summary: dict[str, Any] = {
            "chain": src_cid,
            "display_name": src_provider.display_name,
            "item_count": len(norm_source),
            "goods_gross_nis": goods_gross,
            "total_savings_nis": effective_savings,
            "goods_net_nis": goods_net,
            "delivery_fee_nis": delivery_fee_nis,
            "official_total_with_delivery_nis": official_total_with_delivery_nis,
            "oos_items": oos_items,
            "private_label_item_count": sum(1 for x in norm_source if x["is_private_label"]),
        }
        if fresh_produce_in_cart:
            source_summary["fresh_produce_items"] = fresh_produce_in_cart
        if src_club_quote:
            source_summary["best_club_name"] = src_club_quote.club_name
            source_summary["best_club_discount_nis"] = src_club_disc
            source_summary["best_club_offer_title"] = src_club_quote.title
            source_summary["net_after_club_nis"] = src_after_club

        notes_out = [
            "Live catalog prices on competitor chains reflect single-unit prices; check supermcp_32chain_summary (and verdict.supermcp_promo_leader if present) for multi-buy daily-feed promos across 32 chains.",
            "Act as semantic judge on `items_to_judge` (non-exact/swapped/rejected lines): pick the best similar or private-label candidate from `candidates` directly — or reject mismatches — without needing extra grocery_search calls.",
            "Pass top_fill_items[<chain>] (with any semantic overrides you judged) directly to grocery_cart_fill(chain=..., mode='replace', items=...) ONLY if switching wins.",
        ]
        if fresh_produce_in_cart:
            notes_out.append(
                f"Source cart includes {len(fresh_produce_in_cart)} fresh produce item(s); remind the household that fresh produce normally splits to dedicated produce chains unless they want a single supermarket order."
            )

        out: dict[str, Any] = {
            "ok": True,
            "verdict": verdict,
            "source_cart": source_summary,
            "competitors": competitor_reports,
            "supermcp_32chain_summary": (
                {
                    "total_storefronts_evaluated": smcp_res.get("total_storefronts_evaluated"),
                    "plans": smcp_res.get("plans") or [],
                }
                if isinstance(smcp_res, dict) and smcp_res.get("ok")
                else None
            ),
            "top_fill_items": top_fill,
            "items_to_judge": top_judge,
            "dietary_warnings": live_res.dietary_warnings,
            "notes": notes_out,
            "trace_id": trace_id,
        }
        _tracer.log(
            "tool.result",
            trace_id=trace_id,
            tool="grocery_audit_cart",
            duration_ms=timer.elapsed_ms,
            verdict=verdict["action"],
            winning_chain=verdict["winning_chain"],
            competitor_count=len(competitor_reports),
        )
        return out
    except Exception as exc:
        _tracer.log(
            "tool.error",
            trace_id=trace_id,
            tool="grocery_audit_cart",
            duration_ms=timer.elapsed_ms,
            error=str(exc)[:240],
        )
        raise


@mcp.tool()
async def grocery_cart_get(chain: str) -> dict[str, Any]:
    """Inspect the current live cart (or tracked synced state) on a supermarket chain."""
    trace_id = new_trace_id()
    timer = SpanTimer()
    _tracer.log("tool.call", trace_id=trace_id, tool="grocery_cart_get", chain=chain)
    try:
        provider = _registry.get(chain)
        out = await provider.get_cart()
        _tracer.log("tool.result", trace_id=trace_id, tool="grocery_cart_get", duration_ms=timer.elapsed_ms, chain=chain)
        return out
    except Exception as exc:
        _tracer.log("tool.error", trace_id=trace_id, tool="grocery_cart_get", duration_ms=timer.elapsed_ms, chain=chain, error=str(exc)[:240])
        raise


@mcp.tool()
async def grocery_cart_clear(chain: str) -> dict[str, Any]:
    """Clear the live cart on an authenticated supermarket chain."""
    trace_id = new_trace_id()
    timer = SpanTimer()
    _tracer.log("tool.call", trace_id=trace_id, tool="grocery_cart_clear", chain=chain)
    try:
        provider = _registry.get(chain)
        out = await provider.clear_cart()
        _tracer.log("tool.result", trace_id=trace_id, tool="grocery_cart_clear", duration_ms=timer.elapsed_ms, chain=chain)
        return out
    except Exception as exc:
        _tracer.log("tool.error", trace_id=trace_id, tool="grocery_cart_clear", duration_ms=timer.elapsed_ms, chain=chain, error=str(exc)[:240])
        raise


@mcp.tool()
async def grocery_preferences(
    action: str = "get",
    query: str | None = None,
    canonical_barcode: str | None = None,
    preferred_brand: str | None = None,
    chain_skus: dict[str, dict[str, Any]] | None = None,
    notes: str | None = None,
    rule_key: str | None = None,
    rule_value: Any = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Read or update household product SKU memory, dietary rules, and past filled carts.

    Actions:
    - get: return household rules + saved product SKU mappings
    - save_item: remember a preferred brand/barcode/chain_skus for a query (e.g. 'חלב 3%')
    - delete_item: remove a saved product mapping
    - set_rule: update a household rule (e.g. preferred_chains, city)
    - history: return recent filled carts for fast weekly restocking
    """
    trace_id = new_trace_id()
    timer = SpanTimer()
    _tracer.log("tool.call", trace_id=trace_id, tool="grocery_preferences", action=action, query=query, rule_key=rule_key)
    if action == "get":
        out = {
            "rules": _memory.get_rules(),
            "saved_items": _memory.list_items(limit=limit),
        }
    elif action == "save_item":
        if not query or not query.strip():
            out = {"ok": False, "error": "query is required for save_item."}
        else:
            saved = _memory.save_item(
                query,
                canonical_barcode=canonical_barcode,
                preferred_brand=preferred_brand,
                chain_skus=chain_skus,
                notes=notes,
            )
            out = {"ok": True, "item": saved}
    elif action == "delete_item":
        if not query or not query.strip():
            out = {"ok": False, "error": "query is required for delete_item."}
        else:
            out = {"ok": True, "deleted": _memory.delete_item(query)}
    elif action == "set_rule":
        if not rule_key:
            out = {"ok": False, "error": "rule_key is required for set_rule."}
        else:
            out = {"ok": True, "rule": _memory.set_rule(rule_key, rule_value)}
    elif action == "history":
        out = {"ok": True, "history": _memory.get_cart_history(limit=limit)}
    else:
        out = {"ok": False, "error": f"Unknown action: {action}"}
    _tracer.log("tool.result", trace_id=trace_id, tool="grocery_preferences", duration_ms=timer.elapsed_ms, action=action)
    return out


@mcp.tool()
async def grocery_auth(
    chain: str,
    action: str = "status",
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Configure, check, or clear per-chain session credentials (stored with 0600 permissions, never echoed back).

    Examples:
    - rami_levy: action='set_session', params={'api_key': '...', 'ecom_token': '...', 'cookie': '...', 'store': '331'}
    - shufersal: action='set_session', params={'cookie': '...', 'csrf_token': '...'}
    - tiv_taam: action='set_session', params={'cookie': '...', 'auth_token': '...', 'branch_id': 926}
    - wolt_market: action='set_refresh_token', params={'refresh_token': '<__wrtoken>', 'venue_slug': 'wolt-market-bialik'}
    - victory: action='set_session', params={'branch_id': '55'} (optional branch filter)
    - yochananof: action='set_session', params={'auth_token': '<Bearer token>', 'cart_id': '<optional>'}
    - freshmarket / super_yuda: action='set_session', params={'cookie': '...', 'auth_token': '...', 'branch_id': ...}
    - carrefour / hazi_hinam: public official daily feeds via SuperMCP (no login required).
    - Any chain: action='clear' to delete stored credentials.
    """
    trace_id = new_trace_id()
    timer = SpanTimer()
    # Log only chain, action, and param keys (values are also auto-redacted by TraceLogger)
    _tracer.log(
        "tool.call",
        trace_id=trace_id,
        tool="grocery_auth",
        chain=chain,
        action=action,
        param_keys=sorted((params or {}).keys()),
    )
    try:
        provider = _registry.get(chain)
        if action == "status":
            st = await provider.status()
            out = st.model_dump(exclude_none=True)
        else:
            out = await provider.auth_action(action, params or {})
        _tracer.log("tool.result", trace_id=trace_id, tool="grocery_auth", duration_ms=timer.elapsed_ms, chain=chain, action=action)
        return out
    except Exception as exc:
        _tracer.log("tool.error", trace_id=trace_id, tool="grocery_auth", duration_ms=timer.elapsed_ms, chain=chain, action=action, error=str(exc)[:240])
        raise


@mcp.tool()
async def grocery_discounts(
    action: str = "get",
    channel: str = "online",
    chains: list[str] | None = None,
    amount_nis: float = 350.0,
) -> dict[str, Any]:
    """Read or force-refresh cached club/voucher discounts per supermarket chain from the optional local
    club-discount API (FID_DISCOUNTS_ENABLED / FID_API_URL). Returns no discounts when that API is disabled.

    - `action="get"` (default): cached club discounts for `channel="online"|"in_store"`.
    - `action="refresh"`: force-reloads discounts from the local club-discount API.
    """
    trace_id = new_trace_id()
    timer = SpanTimer()
    force = action.strip().lower() == "refresh"
    _tracer.log("tool.call", trace_id=trace_id, tool="grocery_discounts", action=action, channel=channel, amount_nis=amount_nis)
    snapshot = await _discounts.get_snapshot(force_refresh=force, trace_id=trace_id)
    target_chains = chains or list(CHAIN_FID_QUERIES.keys())
    quotes: dict[str, Any] = {}
    for cid in target_chains:
        q = _discounts.best_quote_from_snapshot(snapshot, cid, purchase_amount_nis=amount_nis, channel=channel)
        if q is not None:
            quotes[cid] = {
                "club_name": q.club_name,
                "title": q.title,
                "discount_nis": q.discount_nis,
                "discount_pct": q.discount_pct,
                "channel": q.channel,
                "min_spend_nis": q.min_spend_nis,
                "max_discount_nis": q.max_discount_nis,
                "double_discount_allowed": q.double_discount_allowed,
                "is_fixed_bundle": q.is_fixed_bundle,
            }
    _tracer.log(
        "tool.result",
        trace_id=trace_id,
        tool="grocery_discounts",
        duration_ms=timer.elapsed_ms,
        deals_found=len(quotes),
    )
    return {
        "channel": channel,
        "amount_nis": amount_nis,
        "wallet_clubs": snapshot.get("wallet_clubs") or [],
        "stale": bool(snapshot.get("stale", False)),
        "cache_path": str(_discounts.cache_path),
        "deals": quotes,
        "trace_id": trace_id,
    }


@mcp.tool()
async def grocery_instant_venues(
    city: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit_wolt: int = 24,
) -> dict[str, Any]:
    """Discover live instant grocery delivery platforms & venues near a location (Wolt Market, Wolt supermarkets, Yango Deli, Direct Express)."""
    return await _instant.list_venues(city=city, lat=lat, lon=lon, limit_wolt=limit_wolt)


@mcp.tool()
async def grocery_instant_search(
    query: str,
    city: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    max_wolt_venues: int = 6,
    preferred_brand: str | None = None,
    limit_per_venue: int = 4,
) -> dict[str, Any]:
    """Search a single grocery item across live instant delivery venues (Wolt venues, Yango Deli, Direct Express) with prices and ETAs."""
    return await _instant.search_single(
        query,
        city=city,
        lat=lat,
        lon=lon,
        max_wolt_venues=max_wolt_venues,
        preferred_brand=preferred_brand,
        limit_per_venue=limit_per_venue,
    )


@mcp.tool()
async def grocery_instant_compare(
    items: list[str | dict[str, Any]],
    city: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    wolt_plus: bool = False,
    include_wolt_market: bool = True,
    include_wolt_chains: bool = True,
    include_yango_deli: bool = True,
    include_direct_express: bool = True,
    include_good_pharm: bool = False,
    include_scheduled_benchmark: bool = True,
    selected_wolt_slugs: list[str] | None = None,
    max_wolt_venues: int = 6,
    sort_by: str = "value",
    apply_discounts: bool = True,
    allow_private_label: bool = True,
    check_dietary: bool = True,
) -> dict[str, Any]:
    """Compare an instant grocery basket across Wolt (Wolt Market + partner supermarkets), Yango Deli, and Direct Express platforms."""
    res = await _instant.compare_basket(
        items,
        city=city,
        lat=lat,
        lon=lon,
        wolt_plus=wolt_plus,
        include_wolt_market=include_wolt_market,
        include_wolt_chains=include_wolt_chains,
        include_yango_deli=include_yango_deli,
        include_direct_express=include_direct_express,
        include_good_pharm=include_good_pharm,
        include_scheduled_benchmark=include_scheduled_benchmark,
        selected_wolt_slugs=selected_wolt_slugs,
        max_wolt_venues=max_wolt_venues,
        sort_by=sort_by,  # type: ignore[arg-type]
        apply_discounts=apply_discounts,
        allow_private_label=allow_private_label,
        check_dietary=check_dietary,
    )
    return res.model_dump(exclude_none=True)


@mcp.tool()
async def grocery_catalog_status() -> dict[str, Any]:
    """Return status and statistics of the local canonical Israeli grocery catalog (Price Transparency Law feeds)."""
    return _catalog.get_meta()


@mcp.tool()
async def grocery_catalog_search(
    query: str,
    limit: int = 15,
    include_produce: bool = True,
) -> dict[str, Any]:
    """Instant (<10ms) typeahead search over the closed canonical Israeli grocery catalog (50k+ real products + produce)."""
    items = _catalog.search(query, limit=limit, include_produce=include_produce)
    return {
        "query": query,
        "count": len(items),
        "items": items,
    }


@mcp.tool()
async def grocery_catalog_match_bulk(
    lines: list[str],
    alts_limit: int = 4,
) -> dict[str, Any]:
    """Auto-match bulk pasted shopping list lines into closed-catalog Israeli grocery items with alternatives."""
    matched = _catalog.match_bulk(lines, alts_limit=alts_limit)
    return {
        "count": len(matched),
        "matches": matched,
    }


@mcp.tool()
async def grocery_catalog_refresh() -> dict[str, Any]:
    """Refresh the local canonical Israeli grocery catalog from official daily Price Transparency Law feeds (8 chains)."""
    return await _catalog.refresh()


@mcp.tool()
async def grocery_debug_logs(
    limit: int = 30,
    trace_id: str | None = None,
    event_prefix: str | None = None,
) -> dict[str, Any]:
    """Inspect recent redacted JSONL observability traces from groceries-mcp for debugging.

    Filter optionally by `trace_id` (returned by grocery_resolve_basket / grocery_search / grocery_cart_fill)
    or `event_prefix` (e.g. 'resolve.', 'supermcp.', 'tool.', 'search.'). Credentials are always redacted.
    """
    events = _tracer.read_recent(limit=limit, trace_id=trace_id, event_prefix=event_prefix)
    return {
        "log_path": str(_tracer.log_path),
        "count": len(events),
        "events": events,
    }


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
