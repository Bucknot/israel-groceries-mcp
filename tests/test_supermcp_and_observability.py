"""Unit tests for SuperMCP integration (Option B) and structured JSONL observability."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from groceries_mcp.adapters import (
    CarrefourProvider,
    HaziHinamProvider,
    ProviderRegistry,
)
from groceries_mcp.adapters.base import GroceryProvider
from groceries_mcp.config import GroceriesConfig
from groceries_mcp.models import (
    CartFillResult,
    CartItemRequest,
    ChainCapabilities,
    ChainId,
    ChainStatus,
    ProductMatch,
)
from groceries_mcp.observability import TraceLogger, new_trace_id, redact_secrets
from groceries_mcp.preferences import GroceryMemory
from groceries_mcp.security import SessionStore
from groceries_mcp.supermcp_client import (
    DeliveryTerms,
    SuperMcpClient,
    extract_tool_json,
    parse_mcp_http_response,
)


def _cfg(tmp_path: Path) -> GroceriesConfig:
    return GroceriesConfig(
        state_dir=tmp_path,
        sessions_dir=tmp_path / "sessions",
        logs_dir=tmp_path / "logs",
        db_path=tmp_path / "groceries.db",
        food_mcp_sessions_dir=tmp_path / "food_sessions",
    )


class _DummyProvider(GroceryProvider):
    def __init__(self, cid: ChainId, name: str, price: float, config: GroceriesConfig, sessions: SessionStore) -> None:
        self.config = config
        self.sessions = sessions
        self.chain_id = cid
        self.display_name = name
        self._price = price

    @property
    def capabilities(self) -> ChainCapabilities:
        return ChainCapabilities()

    async def status(self) -> ChainStatus:
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=False,
            capabilities=self.capabilities,
        )

    async def search_products(
        self,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        return [
            ProductMatch(
                chain=self.chain_id,
                sku=f"{self.chain_id.value}-1",
                name=query,
                price_nis=self._price,
                barcode="7290004122270",
                match_score=95.0,
            )
        ]

    async def fill_cart(self, items: list[CartItemRequest], *, mode: str = "merge") -> CartFillResult:
        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="browser_handoff",
            synced_to_store=False,
            checkout_url="https://example.com/checkout",
            cart_url="https://example.com/cart",
        )


def test_observability_redaction_and_permissions_and_rotation(tmp_path: Path) -> None:
    fake_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123def456ghi789"
    sample = {
        "cookie": "SESSION=supersecretcookie123",
        "auth_token": "tok_secret_999",
        "api_key": "key_secret_888",
        "nested": {
            "ecom_token": "ecom_secret",
            "csrf_token": "csrf_secret",
            "header": f"Bearer my_very_secret_bearer_token_12345",
            "raw_jwt": f"prefix {fake_jwt} suffix",
            "product": "גבינה צהובה עמק",
        },
    }
    redacted = redact_secrets(sample)
    assert redacted["cookie"] == "<redacted>"
    assert redacted["auth_token"] == "<redacted>"
    assert redacted["api_key"] == "<redacted>"
    assert redacted["nested"]["ecom_token"] == "<redacted>"
    assert redacted["nested"]["csrf_token"] == "<redacted>"
    assert "my_very_secret_bearer_token_12345" not in redacted["nested"]["header"]
    assert fake_jwt not in redacted["nested"]["raw_jwt"]
    assert redacted["nested"]["product"] == "גבינה צהובה עמק"

    # File permissions (0600) + UTF-8 Hebrew + trace filtering
    tracer = TraceLogger(tmp_path / "logs", max_bytes=400, backups=2)
    tid1 = new_trace_id()
    tid2 = new_trace_id()
    tracer.log("tool.call", trace_id=tid1, tool="grocery_auth", cookie="NEVER_LEAK_ME", query="חלב 3%")
    tracer.log("resolve.item", trace_id=tid1, query="גבינה צהובה עמק", price_nis=18.9)
    tracer.log("tool.result", trace_id=tid2, tool="grocery_status", ok=True)

    raw_text = tracer.log_path.read_text(encoding="utf-8")
    assert "NEVER_LEAK_ME" not in raw_text
    assert "גבינה צהובה עמק" in raw_text

    file_mode = stat.S_IMODE(os.stat(tracer.log_path).st_mode)
    dir_mode = stat.S_IMODE(os.stat(tracer.log_dir).st_mode)
    assert file_mode == 0o600
    assert dir_mode == 0o700

    by_tid = tracer.read_recent(limit=10, trace_id=tid1)
    assert len(by_tid) == 2
    assert all(e["trace_id"] == tid1 for e in by_tid)

    by_prefix = tracer.read_recent(limit=10, event_prefix="resolve.")
    assert len(by_prefix) == 1
    assert by_prefix[0]["event"] == "resolve.item"

    # Trigger rotation by writing > max_bytes
    for i in range(15):
        tracer.log("resolve.item", trace_id=tid2, idx=i, note="x" * 60)
    assert tracer.log_path.with_name("groceries-mcp.jsonl.1").exists()


def test_supermcp_http_and_sse_parsing() -> None:
    json_payload = '{"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"{\\"ok\\":true}"}]}}'
    parsed_json = parse_mcp_http_response("application/json", json_payload)
    assert extract_tool_json(parsed_json) == {"ok": True}

    sse_payload = f"event: message\ndata: {json_payload}\n\n"
    parsed_sse = parse_mcp_http_response("text/event-stream; charset=utf-8", sse_payload)
    assert extract_tool_json(parsed_sse) == {"ok": True}

    with pytest.raises(RuntimeError):
        extract_tool_json({"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": "boom"}})

    with pytest.raises(RuntimeError):
        extract_tool_json({"jsonrpc": "2.0", "id": 1, "result": {"isError": True, "content": [{"type": "text", "text": "bad"}]}})


@pytest.mark.asyncio
async def test_supermcp_delivery_terms_caching_and_coalescing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tracer = TraceLogger(tmp_path / "logs")
    client = SuperMcpClient(tracer=tracer)
    calls: list[tuple[str, dict[str, Any]]] = []

    async def _fake_call_tool(
        tool_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str | None = None,
        timeout_seconds: float | None = None,
        max_attempts: int = 2,
    ) -> dict[str, Any]:
        calls.append((tool_name, arguments))
        await asyncio.sleep(0.02)
        if tool_name == "list_delivery_options":
            return {
                "services": [
                    {
                        "serviceSlug": "wolt-wolt-market-ben-yehuda",
                        "chainId": "7290058249350",
                        "deliveryFeeFrom": 14,
                        "minimumOrder": 70,
                        "freeDeliveryThreshold": None,
                    },
                    {
                        "serviceSlug": "wolt-wolt-market-bialik",
                        "chainId": "7290058249350",
                        "deliveryFeeFrom": 10,
                        "minimumOrder": 70,
                        "freeDeliveryThreshold": None,
                    },
                    {
                        "serviceSlug": "carrefour-online",
                        "chainId": "7290055700007",
                        "deliveryFeeFrom": 35.9,
                        "minimumOrder": 200,
                        "freeDeliveryThreshold": 500,
                    },
                    {
                        "serviceSlug": "hazi-hinam-online",
                        "chainId": "7290700100008",
                        "deliveryFeeFrom": 35.9,
                        "minimumOrder": 500,
                        "freeDeliveryThreshold": None,
                    },
                ]
            }
        if tool_name == "optimize_delivery":
            return {
                "items": [{"index": 0, "productId": "pid-1", "name": "גבינה צהובה עמק 28% 200 גרם"}],
                "plans": [
                    {
                        "serviceSlug": "carrefour-online",
                        "chainId": "7290055700007",
                        "itemsSubtotal": 18.9,
                        "pricedLines": 1,
                        "priceFeedAsOf": "2026-12-05T00:00:00Z",
                        "lines": [
                            {
                                "productId": "pid-1",
                                "name": "גבינה צהובה עמק 28% 200 גרם",
                                "unitPrice": 18.9,
                                "substituted": False,
                                "link": "https://www.carrefour.co.il/search/7290004122270",
                            }
                        ],
                    },
                    {
                        "serviceSlug": "hazi-hinam-online",
                        "chainId": "7290700100008",
                        "itemsSubtotal": 19.4,
                        "pricedLines": 1,
                        "priceFeedAsOf": "2026-12-05T00:00:00Z",
                        "lines": [],
                    },
                ],
            }
        return {}

    monkeypatch.setattr(client, "call_tool", _fake_call_tool)

    # Delivery terms prefers wolt-wolt-market-bialik (10 NIS) over ben-yehuda (14 NIS) and caches
    terms1 = await client.get_delivery_terms("Givatayim")
    terms2 = await client.get_delivery_terms("גבעתיים")
    assert terms1["wolt_market"].delivery_fee_nis == 10.0
    assert terms1["carrefour"].free_delivery_threshold_nis == 500.0
    assert terms2 == terms1
    assert sum(1 for c in calls if c[0] == "list_delivery_options") == 1

    # Concurrent Carrefour + Hazi Hinam searches coalesce into ONE optimize_delivery call!
    cfg = _cfg(tmp_path)
    sessions = SessionStore(cfg.sessions_dir)
    carrefour = CarrefourProvider(cfg, sessions, client)
    hazi = HaziHinamProvider(cfg, sessions, client)

    c_hits, h_hits = await asyncio.gather(
        carrefour.search_products("גבינה צהובה עמק", preferred_brand="עמק"),
        hazi.search_products("גבינה צהובה עמק", preferred_brand="עמק"),
    )
    assert sum(1 for c in calls if c[0] == "optimize_delivery") == 1
    assert len(c_hits) == 1 and c_hits[0].price_nis == 18.9 and c_hits[0].barcode == "7290004122270"
    assert len(h_hits) == 1 and h_hits[0].price_nis == 19.4

    # Browser handoff cart fill works cleanly
    fill = await carrefour.fill_cart([CartItemRequest(query="גבינה צהובה עמק", quantity=2)])
    assert fill.mode == "browser_handoff"
    assert fill.synced_to_store is False
    assert fill.estimated_subtotal_nis == 37.8
    assert fill.lines[0].product_url == "https://www.carrefour.co.il/search/7290004122270"


@pytest.mark.asyncio
async def test_registry_delivery_fee_enrichment_and_trace_emission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _cfg(tmp_path)
    tracer = TraceLogger(cfg.logs_dir)
    sessions = SessionStore(cfg.sessions_dir)
    memory = GroceryMemory(cfg.db_path)
    supermcp = SuperMcpClient(tracer=tracer)

    async def _fake_terms(city: str = "Givatayim", *, trace_id: str | None = None) -> dict[str, DeliveryTerms]:
        return {
            # Rami Levy cheaper on items (50 NIS) + 35.9 delivery = 85.9
            "rami_levy": DeliveryTerms(
                chain="rami_levy",
                service_slug="rami-levy-online",
                delivery_fee_nis=35.9,
                min_order_nis=None,
                free_delivery_threshold_nis=None,
            ),
            # Wolt Market pricier on items (60 NIS) + 10.0 delivery = 70.0 -> wins delivered!
            "wolt_market": DeliveryTerms(
                chain="wolt_market",
                service_slug="wolt-wolt-market-bialik",
                delivery_fee_nis=10.0,
                min_order_nis=70.0,
                free_delivery_threshold_nis=None,
            ),
        }

    monkeypatch.setattr(supermcp, "get_delivery_terms", _fake_terms)

    reg = ProviderRegistry(supermcp=supermcp, tracer=tracer)
    reg.register(_DummyProvider(ChainId.RAMI_LEVY, "Rami Levy", 50.0, cfg, sessions))
    reg.register(_DummyProvider(ChainId.WOLT_MARKET, "Wolt Market", 60.0, cfg, sessions))

    tid = new_trace_id()
    res = await reg.resolve_basket(["חלב 3%"], memory=memory, trace_id=tid)
    assert res.trace_id == tid
    assert res.cheapest_complete_chain == "rami_levy"
    assert res.cheapest_delivered_chain == "wolt_market"

    by_chain = {s.chain.value: s for s in res.chain_summaries}
    assert by_chain["rami_levy"].estimated_total_with_delivery_nis == 85.9
    assert by_chain["wolt_market"].estimated_total_with_delivery_nis == 70.0
    assert by_chain["wolt_market"].meets_min_order is False  # 60 < 70

    # Verify structured trace events were emitted for this trace_id
    events = tracer.read_recent(limit=20, trace_id=tid)
    event_names = [e["event"] for e in events]
    assert "resolve.item" in event_names
    assert "resolve.summary" in event_names
