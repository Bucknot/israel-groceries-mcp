"""Provider registry + parallel batch basket resolver across Israeli supermarket chains."""

from __future__ import annotations

import asyncio
import re
from statistics import median
from typing import Any

from ..config import PRODUCE_DELIVERY_DEFAULTS, SUPERMARKET_DELIVERY_DEFAULTS
from ..discounts import DiscountCache
from ..models import (
    BasketResolution,
    ChainBasketSummary,
    ChainCategory,
    ChainId,
    ChainStatus,
    ProductMatch,
    ResolvedItem,
    SplitBasketResolution,
)
from ..observability import SpanTimer, TraceLogger
from ..parser import check_dietary_warning, parse_grocery_line
from ..preferences import GroceryMemory
from ..supermcp_client import DeliveryTerms, SuperMcpClient
from .base import (
    GroceryProvider,
    build_substitute_queries,
    classify_basket_items,
    detect_specified_brand,
    infer_barcode_from_shufersal_sku,
    is_store_private_label_barcode,
    is_underspecified_cart_title,
    sort_product_matches,
)


class ProviderRegistry:
    """Manages pluggable supermarket chain adapters and orchestrates parallel batch resolution."""

    def __init__(
        self,
        max_concurrency: int = 6,
        *,
        supermcp: SuperMcpClient | None = None,
        discounts: DiscountCache | None = None,
        tracer: TraceLogger | None = None,
        default_city: str = "Tel Aviv",
    ) -> None:
        self._providers: dict[ChainId, GroceryProvider] = {}
        self._max_concurrency = max_concurrency
        self._supermcp = supermcp
        self._discounts = discounts
        self._tracer = tracer
        self._default_city = default_city

    def register(self, provider: GroceryProvider) -> None:
        self._providers[provider.chain_id] = provider

    def get(self, chain: str | ChainId) -> GroceryProvider:
        cid = chain if isinstance(chain, ChainId) else ChainId(chain.strip().lower())
        if cid not in self._providers:
            raise KeyError(f"Chain '{cid.value}' is not registered.")
        return self._providers[cid]

    def selected(
        self,
        chains: list[str] | None = None,
        *,
        category: ChainCategory | str | None = None,
    ) -> list[GroceryProvider]:
        cat_enum: ChainCategory | None = None
        if category is not None:
            cat_str = category.value if isinstance(category, ChainCategory) else str(category).strip().lower()
            if cat_str and cat_str != "all":
                cat_enum = ChainCategory(cat_str)

        if not chains:
            providers = list(self._providers.values())
        else:
            providers = []
            for c in chains:
                try:
                    providers.append(self.get(c))
                except (ValueError, KeyError):
                    continue
        if cat_enum is not None:
            providers = [p for p in providers if p.category == cat_enum]
        return providers

    async def status_all(
        self,
        chains: list[str] | None = None,
        *,
        category: ChainCategory | str | None = None,
    ) -> list[ChainStatus]:
        providers = self.selected(chains, category=category)
        results = await asyncio.gather(*(p.status() for p in providers), return_exceptions=True)
        out: list[ChainStatus] = []
        for p, r in zip(providers, results):
            if isinstance(r, Exception):
                out.append(
                    ChainStatus(
                        chain=p.chain_id,
                        display_name=p.display_name,
                        category=p.category,
                        authenticated=False,
                        capabilities=p.capabilities,
                        error=str(r)[:180],
                    )
                )
            else:
                out.append(r)
        return out

    async def search_all(
        self,
        query: str,
        *,
        chains: list[str] | None = None,
        category: ChainCategory | str | None = None,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
        trace_id: str | None = None,
    ) -> dict[str, list[ProductMatch]]:
        providers = self.selected(chains, category=category)

        async def _run_one(p: GroceryProvider) -> tuple[str, list[ProductMatch], str | None, float]:
            t = SpanTimer()
            try:
                hits = await p.search_products(
                    query,
                    barcode=barcode,
                    preferred_brand=preferred_brand,
                    limit=limit,
                )
                return p.chain_id.value, hits, None, t.elapsed_ms
            except Exception as exc:
                return p.chain_id.value, [], str(exc)[:180], t.elapsed_ms

        results = await asyncio.gather(*(_run_one(p) for p in providers))
        out: dict[str, list[ProductMatch]] = {}
        chain_diag: dict[str, Any] = {}
        for cid, hits, err, ms in results:
            out[cid] = hits
            chain_diag[cid] = {
                "hits": len(hits),
                "top": (
                    {"sku": hits[0].sku, "name": hits[0].name, "price_nis": hits[0].price_nis, "score": hits[0].match_score}
                    if hits
                    else None
                ),
                "error": err,
                "ms": round(ms, 1),
            }
        if self._tracer:
            self._tracer.log(
                "search.all",
                trace_id=trace_id,
                query=query,
                barcode=barcode,
                preferred_brand=preferred_brand,
                chains=chain_diag,
            )
        return out

    async def resolve_basket(
        self,
        raw_items: list[str | dict[str, Any]],
        *,
        memory: GroceryMemory,
        chains: list[str] | None = None,
        category: ChainCategory | str | None = None,
        channel: str = "online",
        apply_discounts: bool = True,
        use_memory: bool = True,
        check_dietary: bool = True,
        allow_private_label: bool = True,
        trace_id: str | None = None,
    ) -> BasketResolution:
        """Resolve an entire shopping list in parallel across chains with memory-first SKU matching,
        exact barcode propagation (skipping store private-label prefixes on other chains),
        SuperMCP / store-policy delivery-fee enrichment, and cached fid-mcp club discounts."""
        overall_timer = SpanTimer()
        providers = self.selected(chains, category=category)
        rules = memory.get_rules()
        veg_enabled = bool((rules.get("vegetarian_member") or {}).get("enabled", False)) and check_dietary
        city = str(rules.get("city") or self._default_city)

        # Fetch chain statuses, delivery terms, and cached club discounts in parallel
        has_supermarket = any(p.category == ChainCategory.SUPERMARKET for p in providers)

        async def _fetch_delivery() -> dict[str, DeliveryTerms]:
            terms: dict[str, DeliveryTerms] = {}
            if has_supermarket and self._supermcp is not None and self._supermcp.enabled:
                try:
                    terms.update(await self._supermcp.get_delivery_terms(city=city, trace_id=trace_id))
                except Exception:
                    pass
            # Enrich specialty produce chains AND supermarket chains absent from SuperMCP with default store policies
            for p in providers:
                cid = p.chain_id.value
                if cid not in terms and cid in PRODUCE_DELIVERY_DEFAULTS:
                    fee, min_ord, free_th, note = PRODUCE_DELIVERY_DEFAULTS[cid]
                    terms[cid] = DeliveryTerms(
                        chain=cid,
                        service_slug=cid,
                        delivery_fee_nis=fee,
                        min_order_nis=min_ord,
                        free_delivery_threshold_nis=free_th,
                        service_fee_note=note,
                        source="store_policy",
                    )
                elif cid not in terms and cid in SUPERMARKET_DELIVERY_DEFAULTS:
                    fee, min_ord, free_th, note = SUPERMARKET_DELIVERY_DEFAULTS[cid]
                    terms[cid] = DeliveryTerms(
                        chain=cid,
                        service_slug=cid,
                        delivery_fee_nis=fee,
                        min_order_nis=min_ord,
                        free_delivery_threshold_nis=free_th,
                        service_fee_note=note,
                        source="store_policy_fallback",
                    )
            return terms

        async def _fetch_discounts() -> dict[str, Any]:
            if not apply_discounts or self._discounts is None or not self._discounts.enabled:
                return {}
            try:
                return await self._discounts.get_snapshot(trace_id=trace_id)
            except Exception:
                return {}

        statuses, delivery_terms, discount_snapshot = await asyncio.gather(
            self.status_all([p.chain_id.value for p in providers]),
            _fetch_delivery(),
            _fetch_discounts(),
        )
        auth_by_chain = {s.chain.value: s.authenticated for s in statuses}

        # Per-chain semaphores so all 10 supermarket hosts run truly in parallel
        # without queueing behind a single global bottleneck.
        # Carrefour & Hazi Hinam coalesce onto 1 SuperMCP RPC per item, so allow 10 slots there.
        per_chain_limit = max(2, min(self._max_concurrency, 6))
        chain_sems: dict[str, asyncio.Semaphore] = {
            p.chain_id.value: asyncio.Semaphore(
                10 if p.chain_id in (ChainId.CARREFOUR, ChainId.HAZI_HINAM) else per_chain_limit
            )
            for p in providers
        }
        rami_sem = chain_sems.get(ChainId.RAMI_LEVY.value) or asyncio.Semaphore(per_chain_limit)

        # Deduplicate identical normalized queries in raw_items (summing quantities).
        # Accepts either free-text strings ("חלב 3% x2") OR structured dicts
        # ({"query": "...", "name": "...", "generic_query": "...", "barcode": "729...", "quantity": 2, "brand": "...", "lock_brand": false}).
        dedup_entries: list[tuple[str, Any, str | None, str | None, str | None, bool | None]] = []
        seen_by_key: dict[tuple[str, str, str], int] = {}
        for raw_entry in raw_items:
            explicit_bc: str | None = None
            explicit_brand: str | None = None
            generic_query: str | None = None
            lock_brand_flag: bool | None = None
            if isinstance(raw_entry, dict):
                raw_text = str(raw_entry.get("query") or raw_entry.get("name") or "").strip()
                generic_query = str(raw_entry.get("generic_query") or raw_entry.get("generic_name") or "").strip() or None
                if "lock_brand" in raw_entry and raw_entry["lock_brand"] is not None:
                    lock_brand_flag = bool(raw_entry["lock_brand"])
                raw_bc = str(raw_entry.get("barcode") or raw_entry.get("gtin") or "").strip()
                if not raw_bc:
                    sku_val = str(raw_entry.get("sku") or "").strip()
                    raw_bc = infer_barcode_from_shufersal_sku(sku_val) or ""
                if raw_bc and raw_bc.isdigit() and len(raw_bc) >= 8:
                    explicit_bc = raw_bc
                explicit_brand = str(raw_entry.get("brand") or raw_entry.get("preferred_brand") or "").strip() or None
                if not raw_text and not explicit_bc:
                    continue
                parsed_pre = parse_grocery_line(raw_text or explicit_bc or "")
                if raw_entry.get("quantity") is not None:
                    try:
                        q_val = float(raw_entry["quantity"])
                        if q_val > 0:
                            parsed_pre.quantity = q_val
                    except (TypeError, ValueError):
                        pass
                if raw_entry.get("unit"):
                    u_val = str(raw_entry["unit"]).strip().lower()
                    if u_val in ("unit", "kg", "g", "l", "ml"):
                        parsed_pre.unit = u_val
                raw_line = raw_text or explicit_bc or ""
            else:
                if not raw_entry or not str(raw_entry).strip():
                    continue
                raw_line = str(raw_entry)
                parsed_pre = parse_grocery_line(raw_line)

            norm_key = (" ".join(parsed_pre.query.lower().split()), parsed_pre.unit, explicit_bc or "")
            if parsed_pre.query and norm_key in seen_by_key:
                idx = seen_by_key[norm_key]
                prev_raw, prev_parsed, prev_bc, prev_brand, prev_gen, prev_lock = dedup_entries[idx]
                prev_parsed.quantity = round(prev_parsed.quantity + parsed_pre.quantity, 3)
                dedup_entries[idx] = (
                    prev_raw,
                    prev_parsed,
                    prev_bc or explicit_bc,
                    prev_brand or explicit_brand,
                    prev_gen or generic_query,
                    prev_lock if prev_lock is not None else lock_brand_flag,
                )
            else:
                if parsed_pre.query:
                    seen_by_key[norm_key] = len(dedup_entries)
                dedup_entries.append((raw_line, parsed_pre, explicit_bc, explicit_brand, generic_query, lock_brand_flag))

        async def _resolve_one(
            raw_line: str,
            parsed: Any,
            explicit_bc: str | None = None,
            explicit_brand: str | None = None,
            generic_query: str | None = None,
            lock_brand_flag: bool | None = None,
        ) -> ResolvedItem:
            item_timer = SpanTimer()
            if not parsed.query:
                return ResolvedItem(
                    raw=raw_line,
                    query="",
                    quantity=parsed.quantity,
                    unit=parsed.unit,
                    missing_chains=[p.chain_id.value for p in providers],
                    needs_clarification=True,
                    clarification_reason="Empty item text",
                )

            dietary_warn = check_dietary_warning(parsed.query, vegetarian_household_member=veg_enabled)
            mem = memory.lookup_item(parsed.query) if use_memory else None
            query_brand = detect_specified_brand(parsed.query)
            mem_brand = (
                (mem.get("preferred_brand") if mem and mem.get("preferred_brand") else None)
                or (memory.lookup_preferred_brand(parsed.query) if (use_memory and not query_brand) else None)
            )
            specified_brand = explicit_brand or query_brand or mem_brand
            priv_label_owner = is_store_private_label_barcode(explicit_bc)
            is_vague_cart_title = is_underspecified_cart_title(parsed.query)

            # Closed-catalog cheaper-brand policy:
            # When the item comes from the closed Israeli catalog (has generic_query or explicit lock_brand),
            # and "allow cheaper brands" (`allow_private_label=True`) is enabled and the item is NOT locked,
            # search using the clean brand-stripped `generic_query` so cheaper brands/private labels compete
            # on unit price — while keeping `explicit_bc` as an automatic fallback if generic search misses.
            catalog_allow_cheaper = bool(
                (lock_brand_flag is False or (allow_private_label and lock_brand_flag is not True))
                and (generic_query or parsed.query)
            )
            if catalog_allow_cheaper:
                search_query = generic_query or parsed.query
                brand_specified = False
                specified_brand = None
                canonical_bc = None
            elif lock_brand_flag is True:
                search_query = parsed.query
                brand_specified = True
                canonical_bc = explicit_bc if (explicit_bc and not priv_label_owner) else (mem.get("canonical_barcode") if mem else None)
            else:
                search_query = parsed.query
                brand_specified = bool(specified_brand) or (
                    bool(explicit_bc) and not priv_label_owner and (not allow_private_label or is_vague_cart_title)
                )
                canonical_bc = (
                    explicit_bc
                    if (explicit_bc and not priv_label_owner and brand_specified)
                    else ((mem.get("canonical_barcode") if mem else None) if brand_specified else None)
                )
            mem_skus: dict[str, Any] = (mem.get("chain_skus") or {}) if mem else {}

            # Step 1: ONLY for branded items without a saved/explicit canonical barcode, probe Rami Levy first
            # to get an exact EAN barcode so every chain is compared on the exact same branded product.
            # Unbranded items skip Step 1 so all chains run brand-agnostically in parallel from t=0!
            rami_first_hits: list[ProductMatch] = []
            rami_first_match: ProductMatch | None = None
            if brand_specified and not canonical_bc and ChainId.RAMI_LEVY in self._providers:
                async with rami_sem:
                    try:
                        rami_first_hits = await self._providers[ChainId.RAMI_LEVY].search_products(
                            search_query, preferred_brand=specified_brand, limit=3
                        )
                    except Exception:
                        rami_first_hits = []
                if rami_first_hits:
                    rami_first_match = rami_first_hits[0]
                    if (
                        rami_first_match.barcode
                        and len(rami_first_match.barcode) >= 8
                        and rami_first_match.selling_method != "weight"
                        and rami_first_match.match_score >= 70.0
                    ):
                        canonical_bc = rami_first_match.barcode

            # Build progressively simpler core queries for finding in-stock similar replacements
            sub_queries = build_substitute_queries(
                parsed.query,
                generic_query=generic_query,
                specified_brand=specified_brand,
            )

            # Step 2: Query chains in parallel
            async def _match_chain(
                p: GroceryProvider,
            ) -> tuple[str, ProductMatch | None, list[ProductMatch], list[ProductMatch], str | None, float]:
                cid = p.chain_id.value
                ctimer = SpanTimer()
                mem_entry = mem_skus.get(cid)
                min_accept_score = 65.0 if brand_specified else 50.0
                # Reuse Step-1 Rami Levy search results instead of hitting Rami Levy a second time!
                if cid == ChainId.RAMI_LEVY.value and rami_first_hits:
                    if brand_specified and isinstance(mem_entry, dict) and mem_entry.get("sku"):
                        target_sku = str(mem_entry["sku"])
                        for h in rami_first_hits:
                            if h.sku == target_sku:
                                h.from_memory = True
                                return cid, h, rami_first_hits, [], None, ctimer.elapsed_ms
                    return cid, rami_first_hits[0], rami_first_hits, [], None, ctimer.elapsed_ms
                sub_by_sku: dict[str, ProductMatch] = {}
                async with chain_sems[cid]:
                    if brand_specified:
                        # Branded / strict-barcode item: lock to exact barcode (skip store private label on other chains)
                        if explicit_bc and (not priv_label_owner or priv_label_owner == cid):
                            search_bc = explicit_bc
                        else:
                            search_bc = (mem_entry.get("barcode") if isinstance(mem_entry, dict) else None) or canonical_bc
                        try:
                            hits = await p.search_products(
                                search_query,
                                barcode=search_bc,
                                preferred_brand=specified_brand if not (explicit_bc and priv_label_owner and priv_label_owner != cid) else None,
                                limit=5,
                            )
                        except Exception as exc:
                            return cid, None, [], [], str(exc)[:180], ctimer.elapsed_ms
                    else:
                        # Unbranded item with allow_private_label=True: search brand-agnostically first so
                        # cheaper private labels & equivalent brands win on unit price!
                        try:
                            hits = await p.search_products(
                                search_query,
                                barcode=None,
                                preferred_brand=None,
                                limit=5,
                            )
                        except Exception as exc:
                            return cid, None, [], [], str(exc)[:180], ctimer.elapsed_ms
                        # If query search found no strong Tier-1 match (< 70) and we have an explicit non-private-label
                        # barcode (e.g. from closed catalog or cart), rescue with exact barcode!
                        has_strong_query_hit = bool(hits and hits[0].match_score >= 70.0)
                        if (
                            explicit_bc
                            and (not priv_label_owner or priv_label_owner == cid)
                            and not has_strong_query_hit
                        ):
                            try:
                                bc_hits = await p.search_products(
                                    parsed.query,
                                    barcode=explicit_bc,
                                    preferred_brand=None,
                                    limit=3,
                                )
                            except Exception:
                                bc_hits = []
                            if bc_hits:
                                # Keep rescued barcode candidates in Tier 1 (score <= 95) so valid cheaper matches still compare fairly
                                merged_by_sku: dict[str, ProductMatch] = {h.sku: h for h in hits}
                                for bh in bc_hits:
                                    adj = bh.model_copy(update={"match_score": min(bh.match_score, 95.0)})
                                    prev = merged_by_sku.get(adj.sku)
                                    if prev is None or adj.match_score > prev.match_score:
                                        merged_by_sku[adj.sku] = adj
                                hits = sort_product_matches(list(merged_by_sku.values()))[:5]

                    # Smart similar-item fallback when exact/strict match missed
                    top_hit = hits[0] if hits else None
                    if top_hit is None or top_hit.match_score < min_accept_score:
                        for h in hits or []:
                            if h.available and h.match_score >= 48.0:
                                prev = sub_by_sku.get(h.sku)
                                if prev is None or h.match_score > prev.match_score:
                                    sub_by_sku[h.sku] = h
                        for sq in sub_queries:
                            if len(sub_by_sku) >= 3:
                                break
                            if sq.lower() == search_query.lower():
                                continue
                            try:
                                sub_hits = await p.search_products(
                                    sq,
                                    barcode=None,
                                    preferred_brand=None,
                                    limit=5,
                                )
                            except Exception:
                                sub_hits = []
                            for h in sub_hits:
                                if h.available and h.match_score >= 50.0:
                                    prev = sub_by_sku.get(h.sku)
                                    if prev is None or h.match_score > prev.match_score:
                                        sub_by_sku[h.sku] = h
                            if sub_by_sku:
                                break

                if brand_specified and not explicit_bc and isinstance(mem_entry, dict) and mem_entry.get("sku"):
                    target_sku = str(mem_entry["sku"])
                    for h in hits:
                        if h.sku == target_sku:
                            h.from_memory = True
                            return cid, h, hits, [], None, ctimer.elapsed_ms
                    if not hits and mem_entry.get("name"):
                        fallback = ProductMatch(
                            chain=p.chain_id,
                            sku=target_sku,
                            name=str(mem_entry["name"]),
                            price_nis=float(mem_entry.get("price_nis") or 0.0),
                            barcode=search_bc,
                            product_url=mem_entry.get("product_url"),
                            match_score=100.0,
                            from_memory=True,
                        )
                        return cid, fallback, [fallback], [], None, ctimer.elapsed_ms
                sub_opts = sort_product_matches(list(sub_by_sku.values()))[:3]
                return cid, (hits[0] if hits else None), hits, sub_opts, None, ctimer.elapsed_ms

            chain_results = await asyncio.gather(*(_match_chain(p) for p in providers))
            matches: dict[str, ProductMatch] = {}
            substitutes: dict[str, ProductMatch] = {}
            substitute_options: dict[str, list[ProductMatch]] = {}
            candidates_by_chain: dict[str, list[ProductMatch]] = {}
            missing: list[str] = []
            low_confidence = False
            per_chain_trace: dict[str, Any] = {}

            for cid, match, all_hits, sub_opts, err, cms in chain_results:
                # Preserve top compact candidates whenever the match isn't an exact barcode/memory lock,
                # so the LLM agent can act as a semantic judge on novel edge cases or private-label choices
                # without needing follow-up grocery_search round-trips or endless keyword heuristics.
                compact_hits = [
                    (h.model_copy(update={"extra": {}}) if h.extra else h)
                    for h in all_hits[:4]
                ]
                min_accept_score = 65.0 if brand_specified else 50.0
                if err:
                    missing.append(cid)
                    per_chain_trace[cid] = {"status": "error", "error": err, "ms": round(cms, 1)}
                elif match is not None and (match.from_memory or match.match_score >= min_accept_score):
                    # Keep basket response compact (omit verbose provider-internal extra dict)
                    if match.extra:
                        match = match.model_copy(update={"extra": {}})
                    matches[cid] = match
                    is_exact_lock = bool(match.from_memory or match.match_score >= 99.0)
                    if not is_exact_lock and len(compact_hits) > 0:
                        candidates_by_chain[cid] = compact_hits
                    if (
                        not canonical_bc
                        and match.barcode
                        and len(match.barcode) >= 8
                        and match.selling_method != "weight"
                        and match.match_score >= 70.0
                    ):
                        canonical_bc = match.barcode
                    if match.match_score < 65.0 and not match.from_memory:
                        low_confidence = True
                    if not dietary_warn and veg_enabled:
                        matched_diet = check_dietary_warning(match.name, vegetarian_household_member=veg_enabled)
                        if matched_diet:
                            dietary_warn = matched_diet
                    per_chain_trace[cid] = {
                        "status": "matched",
                        "sku": match.sku,
                        "name": match.name,
                        "brand": match.brand,
                        "price_nis": match.price_nis,
                        "unit_price_nis": match.unit_price_nis,
                        "unit_price_base": match.unit_price_base,
                        "score": match.match_score,
                        "from_memory": match.from_memory,
                        "candidates": len(all_hits),
                        "ms": round(cms, 1),
                    }
                else:
                    missing.append(cid)
                    if sub_opts:
                        clean_subs = [(s.model_copy(update={"extra": {}}) if s.extra else s) for s in sub_opts]
                        substitutes[cid] = clean_subs[0]
                        substitute_options[cid] = clean_subs
                    # Even if heuristics rejected the top hit (< 40), surface raw candidates (>= 20)
                    # so the LLM judge can rescue valid edge-case matches without extra searches!
                    if compact_hits and compact_hits[0].match_score >= 20.0:
                        candidates_by_chain[cid] = compact_hits[:3]
                    per_chain_trace[cid] = {
                        "status": "rejected_low_score" if match is not None else "missing",
                        "rejected_top": (
                            {"name": match.name, "score": match.match_score, "price_nis": match.price_nis}
                            if match is not None
                            else None
                        ),
                        "ms": round(cms, 1),
                    }

            resolved = ResolvedItem(
                raw=raw_line,
                query=parsed.query,
                quantity=parsed.quantity,
                unit=parsed.unit,
                brand_specified=brand_specified,
                canonical_barcode=canonical_bc,
                dietary_warning=dietary_warn,
                matches=matches,
                substitutes=substitutes,
                substitute_options=substitute_options,
                candidates=candidates_by_chain,
                missing_chains=missing,
                needs_clarification=(not matches) or low_confidence,
                clarification_reason=(
                    "No product match found on any chain"
                    if not matches
                    else ("Brand/variety mismatch or low match confidence — verify before filling" if low_confidence else None)
                ),
            )
            if self._tracer:
                self._tracer.log(
                    "resolve.item",
                    trace_id=trace_id,
                    duration_ms=item_timer.elapsed_ms,
                    raw=raw_line,
                    query=parsed.query,
                    quantity=parsed.quantity,
                    unit=parsed.unit,
                    brand_specified=brand_specified,
                    preferred_brand=specified_brand,
                    memory_hit=bool(mem),
                    canonical_barcode=canonical_bc,
                    needs_clarification=resolved.needs_clarification,
                    clarification_reason=resolved.clarification_reason,
                    dietary_warning=dietary_warn,
                    chains=per_chain_trace,
                )
            return resolved

        resolved_items = list(
            await asyncio.gather(
                *(
                    _resolve_one(raw_l, parsed_l, bc_l, brand_l, gen_l, lock_l)
                    for raw_l, parsed_l, bc_l, brand_l, gen_l, lock_l in dedup_entries
                )
            )
        )

        # Compute per-item canonical reference pack size (median pack_size_base in dominant unit family)
        # AND per-item median normalized cost across chains that carry it, so chains missing items
        # can be compared apples-to-apples (imputed_full_basket_nis) without penalizing fuller chains!
        item_ref: list[tuple[str | None, float | None, float]] = []
        for item in resolved_items:
            bases = [m.unit_price_base for m in item.matches.values() if m.unit_price_base and m.unit_price_nis is not None]
            if bases:
                dom_base = max(set(bases), key=bases.count)
                sizes = [
                    m.pack_size_base
                    for m in item.matches.values()
                    if m.unit_price_base == dom_base and m.pack_size_base and m.pack_size_base > 0
                ]
                ref_size = float(median(sizes)) if sizes else None
            else:
                dom_base, ref_size = None, None

            per_chain_norm_costs: list[float] = []
            for m in item.matches.values():
                if dom_base and ref_size and m.unit_price_base == dom_base and m.unit_price_nis is not None:
                    if dom_base in ("100g", "100ml"):
                        per_chain_norm_costs.append((m.unit_price_nis / 100.0) * ref_size * item.quantity)
                    else:
                        per_chain_norm_costs.append(m.unit_price_nis * ref_size * item.quantity)
                elif m.price_nis > 0:
                    per_chain_norm_costs.append(m.price_nis * item.quantity)
            median_cost = float(median(per_chain_norm_costs)) if per_chain_norm_costs else 0.0
            item.median_cost_nis = round(median_cost, 2)
            item_ref.append((dom_base, ref_size, median_cost))

        # Build per-chain basket summaries enriched with SuperMCP delivery fees,
        # unit-price normalization, and fair apples-to-apples imputed totals.
        summaries: list[ChainBasketSummary] = []
        total_resolved = len(resolved_items)
        for p in providers:
            cid = p.chain_id.value
            matched_cnt = 0
            substitute_cnt = 0
            missing_names: list[str] = []
            subtotal = 0.0
            norm_total = 0.0
            imputed_total = 0.0
            for item, (dom_base, ref_size, median_cost) in zip(resolved_items, item_ref):
                m = item.matches.get(cid)
                if m:
                    matched_cnt += 1
                    subtotal += m.price_nis * item.quantity
                    if (
                        dom_base
                        and ref_size
                        and m.unit_price_base == dom_base
                        and m.unit_price_nis is not None
                        and (not m.pack_size_base or (ref_size / m.pack_size_base) <= 4.0)
                    ):
                        if dom_base in ("100g", "100ml"):
                            line_norm = (m.unit_price_nis / 100.0) * ref_size * item.quantity
                        else:
                            line_norm = m.unit_price_nis * ref_size * item.quantity
                        # Outlier guard: never let a single anomalous unit-price parse inflate a line >3x
                        raw_line_cost = m.price_nis * item.quantity
                        cap = max(median_cost * 3.0, raw_line_cost * 3.0) if median_cost > 0 else raw_line_cost * 3.0
                        if cap > 0 and line_norm > cap:
                            line_norm = raw_line_cost
                    else:
                        line_norm = m.price_nis * item.quantity
                    norm_total += line_norm
                    imputed_total += line_norm
                else:
                    missing_names.append(item.query or item.raw)
                    if cid in item.substitutes:
                        substitute_cnt += 1
                    imputed_total += median_cost

            subtotal_r = round(subtotal, 2)
            norm_r = round(norm_total, 2) if matched_cnt > 0 else None
            imputed_r = round(imputed_total, 2) if matched_cnt > 0 else None
            dt = delivery_terms.get(cid)
            fee: float | None = None
            min_order: float | None = None
            free_thresh: float | None = None
            total_with_delivery: float | None = None
            imputed_with_delivery: float | None = None
            meets_min: bool | None = None
            fee_source: str | None = None

            min_order_gap = 0.0
            if dt is not None:
                raw_fee = dt.delivery_fee_nis
                min_order = dt.min_order_nis
                free_thresh = dt.free_delivery_threshold_nis
                fee_source = dt.source
                if free_thresh is not None and matched_cnt > 0 and subtotal_r >= free_thresh:
                    effective_fee: float | None = 0.0
                else:
                    effective_fee = raw_fee
                fee = raw_fee  # report the list fee; free-threshold waiver is applied in the totals only
                if effective_fee is not None and matched_cnt > 0:
                    total_with_delivery = round(subtotal_r + effective_fee, 2)
                    if imputed_r is not None:
                        imputed_with_delivery = round(imputed_r + effective_fee, 2)
                if min_order is not None and matched_cnt > 0:
                    meets_min = subtotal_r >= min_order
                    min_order_gap = round(max(0.0, min_order - subtotal_r), 2)

            # Enrich with cached fid-mcp club/voucher discount for this chain's ACTUAL checkout subtotal
            # (never pass inflated imputed_r of missing items to fixed-denomination voucher thresholds!).
            best_club_name: str | None = None
            best_club_disc_nis: float | None = None
            best_club_disc_pct: float | None = None
            best_club_title: str | None = None
            best_club_notes: str | None = None
            net_effective: float | None = imputed_with_delivery if imputed_with_delivery is not None else imputed_r

            if discount_snapshot and self._discounts is not None and matched_cnt > 0:
                q = self._discounts.best_quote_from_snapshot(
                    discount_snapshot,
                    cid,
                    purchase_amount_nis=subtotal_r,
                    channel=channel,
                )
                if q is not None:
                    best_club_name = q.club_name
                    best_club_title = q.title
                    best_club_disc_nis = q.discount_nis
                    best_club_disc_pct = q.discount_pct
                    note_parts: list[str] = []
                    if q.is_fixed_bundle:
                        note_parts.append("מארז קבוע (לא מנוכה אוטומטית מסל מותאם)")
                    elif q.discount_nis == 0.0:
                        note_parts.append("הסל מתחת לערך השובר/מינימום — לא הופעל אוטומטית")
                    if q.double_discount_allowed is True:
                        note_parts.append("כפל מבצעים מאושר")
                    elif q.double_discount_allowed is False:
                        note_parts.append("ללא כפל מבצעים")
                    best_club_notes = " | ".join(note_parts) if note_parts else None
                    if net_effective is not None and q.discount_nis > 0:
                        net_effective = round(max(0.0, net_effective - q.discount_nis), 2)

            summaries.append(
                ChainBasketSummary(
                    chain=p.chain_id,
                    display_name=p.display_name,
                    category=p.category,
                    matched_count=matched_cnt,
                    missing_count=len(missing_names),
                    substitute_count=substitute_cnt,
                    is_complete=(matched_cnt == total_resolved and total_resolved > 0),
                    estimated_subtotal_nis=subtotal_r,
                    normalized_basket_nis=norm_r,
                    imputed_full_basket_nis=imputed_r,
                    delivery_fee_nis=fee,
                    min_order_nis=min_order,
                    min_order_gap_nis=min_order_gap,
                    free_delivery_threshold_nis=free_thresh,
                    estimated_total_with_delivery_nis=total_with_delivery,
                    imputed_total_with_delivery_nis=imputed_with_delivery,
                    meets_min_order=meets_min,
                    delivery_fee_source=fee_source,
                    best_club_name=best_club_name,
                    best_club_discount_nis=best_club_disc_nis,
                    best_club_discount_pct=best_club_disc_pct,
                    best_club_offer_title=best_club_title,
                    best_club_notes=best_club_notes,
                    net_effective_total_nis=net_effective,
                    missing_items=missing_names,
                    authenticated=auth_by_chain.get(cid, False),
                )
            )

        # Fulfillment-first ranking: complete baskets (0 missing) ALWAYS beat partial baskets!
        # For online delivery, also prefer chains that meet minimum order (or have a reachable gap).
        enforce_min = (channel == "online")

        def _basket_tier(s: ChainBasketSummary) -> int:
            if s.matched_count == 0:
                return 3
            # In online mode, demote chains whose hard minimum order is far above the basket
            # (e.g. 300 NIS min on a 55 NIS top-up). Wolt allows checkout via small-order fee,
            # and small reachable gaps stay in the complete tier with a clear UI badge.
            unreachable_min = (
                enforce_min
                and s.meets_min_order is False
                and s.chain != ChainId.WOLT_MARKET
                and s.min_order_gap_nis > max(60.0, s.estimated_subtotal_nis * 0.5)
            )
            if unreachable_min:
                return 2
            return 0 if s.missing_count == 0 else 1

        summaries.sort(
            key=lambda s: (
                _basket_tier(s),
                s.missing_count,
                s.net_effective_total_nis if s.net_effective_total_nis is not None else (
                    s.imputed_full_basket_nis if s.imputed_full_basket_nis is not None else 1e9
                ),
                s.estimated_subtotal_nis if s.matched_count > 0 else 1e9,
            )
        )
        cheapest_apples_to_apples = summaries[0].chain.value if summaries and summaries[0].matched_count > 0 else None

        # Cheapest by unit-price normalized full basket (complete baskets first, then fewest missing)
        norm_ranked = sorted(
            summaries,
            key=lambda s: (
                _basket_tier(s),
                s.missing_count,
                s.imputed_full_basket_nis if s.imputed_full_basket_nis is not None else (
                    s.normalized_basket_nis if s.normalized_basket_nis is not None else 1e9
                ),
            ),
        )
        cheapest_unit_price = norm_ranked[0].chain.value if norm_ranked and norm_ranked[0].matched_count > 0 else None

        # Cheapest by raw checkout subtotal (fewest missing, then lowest subtotal)
        subtotal_ranked = sorted(
            summaries,
            key=lambda s: (s.missing_count, s.estimated_subtotal_nis if s.matched_count > 0 else 1e9),
        )
        cheapest_subtotal = subtotal_ranked[0].chain.value if subtotal_ranked and subtotal_ranked[0].matched_count > 0 else None

        # Cheapest delivered chain among chains with known delivery fees (complete baskets first)
        delivered_candidates = [
            s for s in summaries if s.matched_count > 0 and s.imputed_total_with_delivery_nis is not None
        ]
        if delivered_candidates:
            delivered_candidates.sort(
                key=lambda s: (
                    _basket_tier(s),
                    s.missing_count,
                    s.imputed_total_with_delivery_nis or 1e9,
                )
            )
            cheapest_delivered: str | None = delivered_candidates[0].chain.value
        else:
            cheapest_delivered = cheapest_apples_to_apples

        dietary_warnings = [f"{it.query}: {it.dietary_warning}" for it in resolved_items if it.dietary_warning]
        notes = [
            "Comparison is brand-agnostic for unbranded items and exact-product (barcode-matched) when a brand is specified; ranked apples-to-apples by imputed_full_basket_nis (normalized per gram/ml/unit + median price for missing items).",
            "Pass any chain's resolved SKUs directly to grocery_cart_fill(chain=..., mode='replace', items=[...]) for 1-shot cart filling.",
        ]
        if delivery_terms:
            notes.append(
                f"Delivery fees & minimum orders for {city} enriched via SuperMCP (compare imputed_total_with_delivery_nis, normalized_basket_nis, and estimated_total_with_delivery_nis)."
            )

        if self._tracer:
            self._tracer.log(
                "resolve.summary",
                trace_id=trace_id,
                duration_ms=overall_timer.elapsed_ms,
                total_items=len(resolved_items),
                cheapest_apples_to_apples_chain=cheapest_apples_to_apples,
                cheapest_unit_price_chain=cheapest_unit_price,
                cheapest_complete_chain=cheapest_subtotal,
                cheapest_delivered_chain=cheapest_delivered,
                delivery_terms_chains=sorted(delivery_terms.keys()),
                summaries=[
                    {
                        "chain": s.chain.value,
                        "matched": s.matched_count,
                        "missing": s.missing_count,
                        "normalized_basket_nis": s.normalized_basket_nis,
                        "imputed_full_basket_nis": s.imputed_full_basket_nis,
                        "subtotal_nis": s.estimated_subtotal_nis,
                        "delivery_fee_nis": s.delivery_fee_nis,
                        "total_with_delivery_nis": s.estimated_total_with_delivery_nis,
                        "imputed_total_with_delivery_nis": s.imputed_total_with_delivery_nis,
                    }
                    for s in summaries
                ],
            )

        return BasketResolution(
            total_items=len(resolved_items),
            items=resolved_items,
            chain_summaries=summaries,
            cheapest_complete_chain=cheapest_subtotal,
            cheapest_delivered_chain=cheapest_delivered,
            cheapest_unit_price_chain=cheapest_unit_price,
            cheapest_apples_to_apples_chain=cheapest_apples_to_apples,
            dietary_warnings=dietary_warnings,
            notes=notes,
            trace_id=trace_id,
        )

    async def resolve_split_basket(
        self,
        raw_items: list[str | dict[str, Any]],
        *,
        memory: GroceryMemory,
        supermarket_chains: list[str] | None = None,
        produce_chains: list[str] | None = None,
        channel: str = "online",
        apply_discounts: bool = True,
        use_memory: bool = True,
        check_dietary: bool = True,
        allow_private_label: bool = True,
        trace_id: str | None = None,
    ) -> SplitBasketResolution:
        """Split raw items into supermarket vs fresh produce and resolve both baskets in parallel."""
        super_items, produce_items = classify_basket_items(raw_items)

        async def _resolve_super() -> BasketResolution | None:
            if not super_items:
                return None
            return await self.resolve_basket(
                super_items,
                memory=memory,
                chains=supermarket_chains,
                category=ChainCategory.SUPERMARKET,
                channel=channel,
                apply_discounts=apply_discounts,
                use_memory=use_memory,
                check_dietary=check_dietary,
                allow_private_label=allow_private_label,
                trace_id=trace_id,
            )

        async def _resolve_produce() -> BasketResolution | None:
            if not produce_items:
                return None
            return await self.resolve_basket(
                produce_items,
                memory=memory,
                chains=produce_chains,
                category=ChainCategory.PRODUCE,
                channel=channel,
                apply_discounts=apply_discounts,
                use_memory=use_memory,
                check_dietary=False,
                allow_private_label=allow_private_label,
                trace_id=trace_id,
            )

        super_res, produce_res = await asyncio.gather(_resolve_super(), _resolve_produce())

        produce_below_min = False
        fold_suggestion: str | None = None
        if produce_res and produce_res.chain_summaries:
            # Check if every produce chain with a min_order_nis fails meets_min_order
            with_min = [s for s in produce_res.chain_summaries if s.matched_count > 0 and s.min_order_nis is not None]
            if with_min and all(s.meets_min_order is False for s in with_min):
                best_sub = max((s.estimated_subtotal_nis for s in with_min), default=0.0)
                lowest_min = min((s.min_order_nis or 0.0) for s in with_min)
                produce_below_min = True
                fold_suggestion = (
                    f"סל הירקות והפירות (כ-{best_sub:.0f} ₪) נמוך ממינימום ההזמנה של רשתות הירקות ({lowest_min:.0f} ₪). "
                    "אפשר להזמין מרשת ללא מינימום (כמו כרמלה), להוסיף פריטים, או לשלב את הירקות בסל הסופר הפעם (split_produce=False)."
                )

        notes = [
            f"Split {len(super_items)} supermarket items and {len(produce_items)} fresh produce items (including staples) across dedicated chains.",
            "Pass split_produce=False only if the user explicitly asks to include fresh vegetables/fruits in the regular supermarket cart.",
        ]
        if fold_suggestion:
            notes.append(fold_suggestion)

        return SplitBasketResolution(
            split_produce=True,
            total_items=len(super_items) + len(produce_items),
            supermarket_items=super_items,
            produce_items=produce_items,
            supermarket_basket=super_res,
            produce_basket=produce_res,
            produce_below_min_order=produce_below_min,
            fold_suggestion=fold_suggestion,
            notes=notes,
            trace_id=trace_id,
        )
