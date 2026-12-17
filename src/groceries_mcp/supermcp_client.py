"""Async Streamable HTTP MCP client for SuperMCP (https://supermcp.co.il/mcp).

SuperMCP is a public, free, zero-auth MCP server built on Israel's official
Price Transparency Law daily feeds (32+ chains) and verified storefront delivery
terms. Used inside groceries-mcp for:
  1. Real delivery fees, minimum order, and free-delivery thresholds per chain.
  2. Read-only official-feed catalog pricing for WAF-protected chains
     (Carrefour, Hazi Hinam) without scraping or bypassing any WAF.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from .observability import SpanTimer, TraceLogger

DEFAULT_SUPERMCP_URL = "https://supermcp.co.il/mcp"

# Map SuperMCP serviceSlug / chainId -> our canonical ChainId string
SLUG_TO_CHAIN: dict[str, str] = {
    "rami-levy-online": "rami_levy",
    "shufersal-online": "shufersal",
    "tiv-taam-519": "tiv_taam",
    "wolt-wolt-market-bialik": "wolt_market",
    "victory-online": "victory",
    "carrefour-online": "carrefour",
    "hazi-hinam-online": "hazi_hinam",
}

CHAIN_ID_TO_CANONICAL: dict[str, str] = {
    "7290058140886": "rami_levy",
    "7290027600007": "shufersal",
    "7290873255550": "tiv_taam",
    "7290058249350": "wolt_market",
    "7290696200003": "victory",
    "7290055700007": "carrefour",
    "7290700100008": "hazi_hinam",
}

# Preferred serviceSlug when a chain has multiple storefronts (e.g. Wolt venues, Carrefour/Quik)
PREFERRED_SLUG_BY_CHAIN: dict[str, str] = {
    "wolt_market": "wolt-wolt-market-bialik",
    "carrefour": "carrefour-online",
    "hazi_hinam": "hazi-hinam-online",
    "rami_levy": "rami-levy-online",
    "shufersal": "shufersal-online",
    "tiv_taam": "tiv-taam-519",
    "victory": "victory-online",
}

# City name normalization (Hebrew preferred by SuperMCP)
CITY_ALIASES: dict[str, str] = {
    "givatayim": "גבעתיים",
    "tel aviv": "תל אביב",
    "ramat gan": "רמת גן",
}


@dataclass(frozen=True)
class DeliveryTerms:
    chain: str
    service_slug: str
    delivery_fee_nis: float | None
    min_order_nis: float | None
    free_delivery_threshold_nis: float | None
    service_fee_note: str | None = None
    confidence: str | None = None
    source: str = "supermcp"


def parse_mcp_http_response(content_type: str, text: str) -> dict[str, Any]:
    """Parse either application/json or text/event-stream Streamable HTTP MCP response."""
    ct = (content_type or "").lower()
    if "text/event-stream" in ct:
        data_lines: list[str] = []
        for line in text.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    data_lines.append(payload)
        if not data_lines:
            raise ValueError("Empty SSE response from SuperMCP")
        return json.loads(data_lines[-1])
    return json.loads(text)


def extract_tool_json(rpc_response: dict[str, Any]) -> dict[str, Any]:
    """Extract the parsed JSON payload from an MCP tools/call JSON-RPC result."""
    if "error" in rpc_response and rpc_response["error"]:
        raise RuntimeError(f"SuperMCP RPC error: {rpc_response['error']}")
    result = rpc_response.get("result") or {}
    if result.get("isError"):
        content = result.get("content") or []
        msg = content[0].get("text", "SuperMCP tool error") if content else "SuperMCP tool error"
        raise RuntimeError(str(msg)[:300])
    content = result.get("content") or []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
            return json.loads(block["text"])
    return {}


class SuperMcpClient:
    """Resilient async client for SuperMCP with TTL caching and in-flight request coalescing."""

    def __init__(
        self,
        *,
        url: str = DEFAULT_SUPERMCP_URL,
        timeout_seconds: float = 12.0,
        price_timeout_seconds: float = 8.0,
        enabled: bool = True,
        tracer: TraceLogger | None = None,
        delivery_ttl_seconds: float = 1800.0,
        price_ttl_seconds: float = 120.0,
        price_circuit_failure_threshold: int = 2,
        price_circuit_cooldown_seconds: float = 120.0,
    ) -> None:
        self.url = url
        self.timeout_seconds = timeout_seconds
        self.price_timeout_seconds = price_timeout_seconds
        self.enabled = enabled
        self.tracer = tracer
        self.delivery_ttl_seconds = delivery_ttl_seconds
        self.price_ttl_seconds = price_ttl_seconds
        self.price_circuit_failure_threshold = price_circuit_failure_threshold
        self.price_circuit_cooldown_seconds = price_circuit_cooldown_seconds
        self._req_id = 0
        self._delivery_cache: dict[str, tuple[float, dict[str, DeliveryTerms]]] = {}
        self._price_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
        self._inflight_price: dict[tuple[str, str], asyncio.Future[dict[str, Any]]] = {}
        self._price_consecutive_failures = 0
        self._price_circuit_open_until = 0.0
        # Cap concurrent RPCs to SuperMCP so large baskets don't trigger `service_busy`
        self._rpc_semaphore = asyncio.Semaphore(3)

    def _normalize_city(self, city: str) -> str:
        c = (city or "").strip()
        return CITY_ALIASES.get(c.lower(), c or "תל אביב")

    async def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str | None = None,
        timeout_seconds: float | None = None,
        max_attempts: int = 2,
    ) -> dict[str, Any]:
        """Execute a single stateless MCP tools/call RPC against SuperMCP."""
        if not self.enabled:
            return {}
        self._req_id += 1
        timer = SpanTimer()
        effective_timeout = timeout_seconds if timeout_seconds is not None else self.timeout_seconds
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        attempts = max(1, max_attempts)
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                async with self._rpc_semaphore:
                    async with httpx.AsyncClient(timeout=effective_timeout) as client:
                        resp = await client.post(self.url, headers=headers, json=payload)
                        resp.raise_for_status()
                rpc_obj = parse_mcp_http_response(resp.headers.get("content-type", ""), resp.text)
                parsed = extract_tool_json(rpc_obj)
                if self.tracer:
                    self.tracer.log(
                        "supermcp.rpc",
                        trace_id=trace_id,
                        duration_ms=timer.elapsed_ms,
                        tool=tool_name,
                        ok=True,
                        http_status=resp.status_code,
                        attempts=attempt + 1,
                    )
                return parsed
            except Exception as exc:
                last_exc = exc
                err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
                err_low = err_msg.lower()
                is_retryable = (
                    isinstance(exc, httpx.TimeoutException)
                    or "service_busy" in err_low
                    or "429" in err_low
                    or "busy" in err_low
                    or "timeout" in err_low
                )
                if is_retryable and attempt + 1 < attempts:
                    await asyncio.sleep(0.6 * (attempt + 1))
                    continue
                if self.tracer:
                    self.tracer.log(
                        "supermcp.rpc",
                        trace_id=trace_id,
                        duration_ms=timer.elapsed_ms,
                        tool=tool_name,
                        ok=False,
                        attempts=attempt + 1,
                        error=err_msg[:240],
                    )
                raise
        assert last_exc is not None
        raise last_exc

    async def get_delivery_terms(
        self,
        city: str = "Tel Aviv",
        *,
        trace_id: str | None = None,
    ) -> dict[str, DeliveryTerms]:
        """Fetch (and cache) per-chain delivery fees and min-order terms for a city."""
        if not self.enabled:
            return {}
        norm_city = self._normalize_city(city)
        now = time.monotonic()
        cached = self._delivery_cache.get(norm_city)
        if cached and (now - cached[0]) < self.delivery_ttl_seconds:
            if self.tracer:
                self.tracer.log(
                    "supermcp.delivery_terms",
                    trace_id=trace_id,
                    city=norm_city,
                    cache_hit=True,
                    chains_found=len(cached[1]),
                )
            return cached[1]

        try:
            data = await self.call_tool(
                "list_delivery_options",
                {"city": norm_city},
                trace_id=trace_id,
            )
        except Exception:
            return cached[1] if cached else {}

        services = data.get("services") or data.get("options") or []
        by_chain: dict[str, DeliveryTerms] = {}
        for svc in services:
            if not isinstance(svc, dict):
                continue
            slug = str(svc.get("serviceSlug") or "")
            raw_cid = str(svc.get("chainId") or "")
            chain = SLUG_TO_CHAIN.get(slug) or CHAIN_ID_TO_CANONICAL.get(raw_cid)
            if not chain:
                continue
            # If we already have the preferred storefront slug for this chain, keep it
            preferred = PREFERRED_SLUG_BY_CHAIN.get(chain)
            if chain in by_chain and by_chain[chain].service_slug == preferred:
                continue
            if chain in by_chain and slug != preferred:
                continue

            fee_raw = svc.get("deliveryFeeFrom")
            min_raw = svc.get("minimumOrder")
            free_raw = svc.get("freeDeliveryThreshold")
            dt_meta = svc.get("deliveryTerms") if isinstance(svc.get("deliveryTerms"), dict) else {}
            by_chain[chain] = DeliveryTerms(
                chain=chain,
                service_slug=slug,
                delivery_fee_nis=float(fee_raw) if isinstance(fee_raw, (int, float)) else None,
                min_order_nis=float(min_raw) if isinstance(min_raw, (int, float)) else None,
                free_delivery_threshold_nis=float(free_raw) if isinstance(free_raw, (int, float)) else None,
                service_fee_note=svc.get("serviceFeeDescription"),
                confidence=dt_meta.get("confidence"),
            )

        self._delivery_cache[norm_city] = (now, by_chain)
        if self.tracer:
            self.tracer.log(
                "supermcp.delivery_terms",
                trace_id=trace_id,
                city=norm_city,
                cache_hit=False,
                chains_found=len(by_chain),
            )
        return by_chain

    async def compare_basket_compact(
        self,
        items: list[str | dict[str, Any]],
        *,
        city: str = "Tel Aviv",
        include_club: bool = True,
        include_coupon: bool = True,
        allow_private_label: bool = True,
        max_plans: int = 10,
        dedupe_wolt: bool = True,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """Call SuperMCP `optimize_delivery` for a full basket and return a compact, promo-inclusive summary.

        - Enforces strict `gtin` XOR `query` per line (never triggers SuperMCP -32602 validation errors).
        - When `allow_private_label=True` (default), sends Hebrew `query` for unbranded generic items so
          SuperMCP's `preference="cheapest"` compares every chain's cheaper private-label equivalents,
          while keeping exact `gtin` for explicitly branded items and vague titles (e.g. "ממרח בצנצנת").
        - Compresses 60KB+ raw responses down to ~4KB so tool output is NEVER truncated/omitted.
        """
        from .adapters.base import (
            detect_specified_brand,
            infer_barcode_from_shufersal_sku,
            is_store_private_label_barcode,
            is_underspecified_cart_title,
        )
        from .parser import parse_grocery_line

        if not self.enabled:
            return {"ok": False, "error": "SuperMCP is disabled."}

        norm_city = self._normalize_city(city)
        smcp_items: list[dict[str, Any]] = []
        input_labels: list[str] = []

        for raw in items:
            if len(smcp_items) >= 50:
                break
            gtin: str | None = None
            query: str = ""
            generic_query: str | None = None
            lock_brand_flag: bool | None = None
            qty: float = 1.0
            pref_brand: str | None = None
            if isinstance(raw, dict):
                query = str(raw.get("query") or raw.get("name") or "").strip()
                generic_query = str(raw.get("generic_query") or raw.get("generic_name") or "").strip() or None
                if "lock_brand" in raw and raw["lock_brand"] is not None:
                    lock_brand_flag = bool(raw["lock_brand"])
                pref_brand = str(raw.get("brand") or raw.get("preferred_brand") or "").strip() or None
                raw_bc = str(raw.get("gtin") or raw.get("barcode") or "").strip()
                if not raw_bc:
                    sku_v = str(raw.get("sku") or "").strip()
                    raw_bc = infer_barcode_from_shufersal_sku(sku_v) or ""
                if raw_bc and raw_bc.isdigit() and len(raw_bc) >= 8:
                    gtin = raw_bc
                if raw.get("pack_qty") is not None:
                    try:
                        qty = float(raw["pack_qty"])
                    except (TypeError, ValueError):
                        qty = 1.0
                elif raw.get("quantity") is not None:
                    try:
                        qty = float(raw["quantity"])
                    except (TypeError, ValueError):
                        qty = 1.0
                if query:
                    parsed = parse_grocery_line(query)
                    if qty == 1.0 and parsed.quantity != 1.0:
                        qty = parsed.quantity
                    query = parsed.query or query
            else:
                text = str(raw or "").strip()
                if not text:
                    continue
                parsed = parse_grocery_line(text)
                query = parsed.query or text
                qty = parsed.quantity

            # Do NOT send store-exclusive private-label barcodes (e.g. Shufersal 7296073*) as GTIN.
            # When the item comes from our closed catalog with generic_query and allow_private_label=True
            # (and not locked), send generic_query so SuperMCP's preference="cheapest" compares cheaper brands!
            is_priv = bool(gtin and is_store_private_label_barcode(gtin))
            is_branded = bool(detect_specified_brand(query, preferred_brand=pref_brand))
            is_vague = is_underspecified_cart_title(query)
            if (lock_brand_flag is False or (allow_private_label and lock_brand_flag is not True)) and (generic_query or query):
                use_gtin = False
                effective_query = generic_query or query
            elif lock_brand_flag is True:
                use_gtin = bool(gtin and not is_priv)
                effective_query = query
            elif allow_private_label:
                use_gtin = bool(gtin and not is_priv and (is_branded or is_vague or not query))
                effective_query = query
            else:
                use_gtin = bool(gtin and not is_priv)
                effective_query = query
            if not use_gtin and not effective_query:
                if gtin:
                    use_gtin = True
                else:
                    continue

            spec: dict[str, Any] = {"gtin": gtin} if use_gtin else {"query": effective_query[:200]}
            pack_int = int(round(qty))
            if pack_int > 1:
                spec["pack_qty"] = pack_int
            smcp_items.append(spec)
            input_labels.append(query or gtin or "")

        if not smcp_items:
            return {"ok": False, "error": "No valid items provided for SuperMCP comparison."}

        # Request response_detail="standard" so SuperMCP populates `lines` and `missingItems`
        # on EVERY storefront (default "summary" omits `lines` on all non-recommended chains,
        # which silently zeroed out promo_count / promo_savings_nis / missing_items).
        # Python still compresses the returned payload down to ~4KB, so LLM context stays tiny.
        data = await self.call_tool(
            "optimize_delivery",
            {
                "city": norm_city,
                "include_club": include_club,
                "include_coupon": include_coupon,
                "preference": "cheapest",
                "response_detail": "standard",
                "items": smcp_items,
            },
            trace_id=trace_id,
            timeout_seconds=30.0,
            max_attempts=2,
        )

        raw_plans = data.get("plans") or []
        compact_plans: list[dict[str, Any]] = []
        seen_wolt_chains: set[str] = set()

        for plan in raw_plans:
            if not isinstance(plan, dict):
                continue
            slug = str(plan.get("serviceSlug") or "")
            raw_cid = str(plan.get("chainId") or "")
            canonical = SLUG_TO_CHAIN.get(slug) or CHAIN_ID_TO_CANONICAL.get(raw_cid)

            # Collapse duplicate Wolt storefronts (e.g. 5 Wolt Victory branches) to cheapest per chain
            if dedupe_wolt and slug.startswith("wolt-"):
                wolt_group = raw_cid or slug.split("-", 2)[1]
                if wolt_group in seen_wolt_chains:
                    continue
                seen_wolt_chains.add(wolt_group)

            lines = plan.get("lines") or []
            promos: list[dict[str, Any]] = []
            promo_savings = 0.0
            for ln in lines:
                if not isinstance(ln, dict):
                    continue
                if ln.get("promoApplied"):
                    unit_p = float(ln.get("unitPrice") or 0.0)
                    ln_qty = float(ln.get("qty") or 1.0)
                    ln_tot = float(ln.get("lineTotal") or 0.0)
                    reg_tot = round(unit_p * ln_qty, 2)
                    saved = round(max(0.0, reg_tot - ln_tot), 2)
                    promo_savings += saved
                    promos.append(
                        {
                            "name": str(ln.get("name") or "")[:60],
                            "qty": ln_qty,
                            "promo_total_nis": round(ln_tot, 2),
                            "saved_nis": saved,
                            "description": str(ln.get("promoDescription") or "")[:90],
                        }
                    )

            raw_missing = plan.get("missingItems") or []
            missing_names: list[str] = []
            for m in raw_missing:
                if isinstance(m, dict):
                    lbl = str(m.get("name") or m.get("query") or m.get("gtin") or "").strip()
                    if lbl:
                        missing_names.append(lbl[:60])
                elif isinstance(m, str) and m.strip():
                    missing_names.append(m.strip()[:60])

            deliv_fee = plan.get("deliveryFee")
            if deliv_fee is None:
                deliv_fee = plan.get("assumedDeliveryFee")
            svc_fee = plan.get("serviceFee")

            entry: dict[str, Any] = {
                "service_slug": slug,
                "chain_name": str(plan.get("brand") or plan.get("chainName") or slug),
                "priced_lines": int(plan.get("pricedLines") or 0),
                "requested_lines": int(plan.get("requestedLines") or len(smcp_items)),
                "items_subtotal_nis": plan.get("itemsSubtotal"),
                "items_comparable_subtotal_nis": plan.get("itemsComparableSubtotal"),
                "delivery_fee_nis": deliv_fee,
                "delivered_comparable_total_nis": plan.get("deliveredComparableTotal"),
                "meets_minimum": plan.get("meetsMinimum"),
                "minimum_order_nis": plan.get("minimumOrder"),
                "promo_count": len(promos),
                "promo_savings_nis": round(promo_savings, 2),
                "handoff_url": plan.get("handoffUrl"),
            }
            if isinstance(svc_fee, (int, float)) and float(svc_fee) > 0:
                entry["service_fee_nis"] = round(float(svc_fee), 2)
            if canonical:
                entry["canonical_chain"] = canonical
            if promos:
                entry["active_promos"] = promos[:8]
            if missing_names:
                entry["missing_items"] = missing_names[:12]
            if plan.get("priceFeedAsOf"):
                entry["price_feed_as_of"] = str(plan["priceFeedAsOf"])
            compact_plans.append(entry)
            if len(compact_plans) >= max_plans:
                break

        return {
            "ok": True,
            "city": norm_city,
            "requested_items": len(smcp_items),
            "total_storefronts_evaluated": len(raw_plans),
            "plans": compact_plans,
            "unresolved_items": data.get("unresolvedItems") or [],
        }

    async def price_single_item(
        self,
        query: str,
        *,
        barcode: str | None = None,
        city: str = "Tel Aviv",
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """Call optimize_delivery for a single Hebrew item query (or exact GTIN) with TTL cache + coalescing.

        Coalescing ensures that when multiple SuperMCP-backed chains (e.g. Carrefour and
        Hazi Hinam) resolve the same item in parallel, only ONE RPC call is sent.
        """
        from .adapters.base import is_store_private_label_barcode

        bc_clean = (barcode or "").strip()
        use_gtin = bool(bc_clean.isdigit() and len(bc_clean) >= 8 and not is_store_private_label_barcode(bc_clean))
        if not self.enabled or (not use_gtin and not query.strip()):
            return {}
        norm_city = self._normalize_city(city)
        item_spec: dict[str, Any] = {"gtin": bc_clean} if use_gtin else {"query": query.strip()}
        key = (norm_city, f"gtin:{bc_clean}" if use_gtin else query.strip().lower())
        now = time.monotonic()
        cached = self._price_cache.get(key)
        if cached and (now - cached[0]) < self.price_ttl_seconds:
            return cached[1]

        if now < self._price_circuit_open_until:
            return {}

        inflight = self._inflight_price.get(key)
        if inflight is not None:
            return await inflight

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._inflight_price[key] = fut
        try:
            data = await self.call_tool(
                "optimize_delivery",
                {
                    "city": norm_city,
                    "items": [item_spec],
                    "resolution_mode": "fast",
                    "response_detail": "standard",
                },
                trace_id=trace_id,
                timeout_seconds=self.price_timeout_seconds,
                max_attempts=1,
            )
            self._price_consecutive_failures = 0
            self._price_cache[key] = (time.monotonic(), data)
            if not fut.done():
                fut.set_result(data)
            return data
        except Exception:
            self._price_consecutive_failures += 1
            if self._price_consecutive_failures >= self.price_circuit_failure_threshold:
                self._price_circuit_open_until = time.monotonic() + self.price_circuit_cooldown_seconds
                if self.tracer:
                    self.tracer.log(
                        "supermcp.circuit_open",
                        trace_id=trace_id,
                        consecutive_failures=self._price_consecutive_failures,
                        cooldown_seconds=self.price_circuit_cooldown_seconds,
                    )
            if not fut.done():
                fut.set_result({})
            return {}
        finally:
            self._inflight_price.pop(key, None)
