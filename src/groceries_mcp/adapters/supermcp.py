"""SuperMCP official-feed adapters for WAF-protected Israeli chains (Carrefour, Hazi Hinam).

Uses SuperMCP's public MCP endpoint (https://supermcp.co.il/mcp), which serves
Israel's official Price Transparency Law daily feeds — zero WAF bypass or scraping.
Cart filling returns a clean browser-handoff manifest with direct store search URLs.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..config import GroceriesConfig
from ..models import (
    CartFillResult,
    CartItemRequest,
    CartLine,
    ChainCapabilities,
    ChainId,
    ChainStatus,
    ProductMatch,
)
from ..security import SessionStore, sanitize_text
from ..supermcp_client import SuperMcpClient
from .base import GroceryProvider, barcodes_equal, compute_unit_price, score_product_match


class SuperMcpChainProvider(GroceryProvider):
    """Read-only official Price Transparency Law feed provider backed by SuperMCP."""

    service_slug: str = ""
    supermcp_chain_id: str = ""
    storefront_url: str = ""
    search_url_template: str = ""

    def __init__(
        self,
        config: GroceriesConfig,
        sessions: SessionStore,
        supermcp: SuperMcpClient,
    ) -> None:
        self.config = config
        self.sessions = sessions
        self.supermcp = supermcp

    @property
    def capabilities(self) -> ChainCapabilities:
        return ChainCapabilities(
            catalog_api=True,
            barcode_lookup=True,
            cart_api=False,
            cart_read_api=False,
            browser_manifest=True,
            notes=(
                f"{self.display_name} prices via SuperMCP official Price Transparency Law daily feed "
                "(read-only; cart filled via browser handoff links)."
            ),
        )

    def _build_search_url(self, query_or_barcode: str) -> str:
        if not query_or_barcode:
            return self.storefront_url
        return self.search_url_template.format(q=quote(query_or_barcode))

    async def status(self) -> ChainStatus:
        return ChainStatus(
            chain=self.chain_id,
            display_name=self.display_name,
            authenticated=False,
            store_context=f"SuperMCP official daily feed ({self.service_slug}, city={self.config.default_city})",
            capabilities=self.capabilities,
            auth_hint="Read-only official Price Transparency Law feed via SuperMCP; checkout opens on store website.",
        )

    async def search_products(
        self,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        bc_clean = (barcode or "").strip() or None
        if not self.supermcp.enabled or (not query.strip() and not bc_clean):
            return []

        data = await self.supermcp.price_single_item(query, barcode=bc_clean, city=self.config.default_city)
        if bc_clean and query.strip() and not (data.get("plans") or []):
            data = await self.supermcp.price_single_item(query, barcode=None, city=self.config.default_city)
        plans = data.get("plans") or []
        resolved_items = data.get("items") or []

        target_plan: dict[str, Any] | None = None
        for plan in plans:
            if not isinstance(plan, dict):
                continue
            if plan.get("serviceSlug") == self.service_slug or (
                self.supermcp_chain_id and str(plan.get("chainId") or "") == self.supermcp_chain_id
            ):
                target_plan = plan
                if plan.get("serviceSlug") == self.service_slug:
                    break

        if not target_plan or int(target_plan.get("pricedLines") or 0) <= 0:
            return []

        lines = target_plan.get("lines") or []
        line0 = lines[0] if lines and isinstance(lines[0], dict) else {}
        item0 = resolved_items[0] if resolved_items and isinstance(resolved_items[0], dict) else {}

        raw_price = line0.get("unitPrice") if line0.get("unitPrice") is not None else target_plan.get("itemsSubtotal")
        if not isinstance(raw_price, (int, float)) or float(raw_price) <= 0:
            return []
        price_nis = round(float(raw_price), 2)

        raw_name = line0.get("name") or item0.get("name") or query
        name = sanitize_text(str(raw_name), max_len=200)
        product_id = str(line0.get("productId") or item0.get("productId") or "")
        link = line0.get("link") or self._build_search_url(barcode or name)

        # Extract barcode from Carrefour-style search link if present (e.g. .../search/7290000052311)
        extracted_bc: str | None = barcode
        if not extracted_bc and isinstance(link, str):
            tail = link.rstrip("/").rsplit("/", 1)[-1]
            if tail.isdigit() and len(tail) >= 8:
                extracted_bc = tail

        is_exact_bc = barcodes_equal(bc_clean, extracted_bc) and not bool(line0.get("substituted"))
        score = score_product_match(
            query or name,
            name,
            preferred_brand=preferred_brand,
            exact_barcode=is_exact_bc,
        )
        # If SuperMCP explicitly marked the line as substituted, cap confidence so the agent verifies!
        if line0.get("substituted"):
            score = min(score, 60.0)

        up_nis, up_base, pack_base, ppu_label = compute_unit_price(
            price_nis,
            name=name,
            selling_method="unit",
        )

        sku = extracted_bc or product_id or f"{self.chain_id.value}:{name[:32]}"
        extra: dict[str, Any] = {
            "source": "supermcp_official_feed",
            "service_slug": self.service_slug,
        }
        if target_plan.get("priceFeedAsOf"):
            extra["price_feed_as_of"] = str(target_plan["priceFeedAsOf"])
        if line0.get("substituted"):
            extra["substituted"] = True
            extra["substitution_reason"] = str(line0.get("substitutionReason") or "")

        return [
            ProductMatch(
                chain=self.chain_id,
                sku=sku,
                name=name,
                price_nis=price_nis,
                barcode=extracted_bc,
                price_per_unit=ppu_label,
                unit_price_nis=up_nis,
                unit_price_base=up_base,
                pack_size_base=pack_base,
                selling_method="unit",
                available=True,
                product_url=str(link),
                match_score=score,
                extra=extra,
            )
        ][:limit]

    async def fill_cart(
        self,
        items: list[CartItemRequest],
        *,
        mode: str = "merge",
    ) -> CartFillResult:
        lines: list[CartLine] = []
        failed: list[str] = []
        subtotal = 0.0

        for req in items:
            query_str = (req.query or req.name or req.sku or "").strip()
            matched: ProductMatch | None = None
            if query_str:
                hits = await self.search_products(query_str, limit=1)
                matched = hits[0] if hits else None

            if matched:
                line_total = round(matched.price_nis * req.quantity, 2)
                subtotal += line_total
                lines.append(
                    CartLine(
                        sku=matched.sku,
                        name=matched.name,
                        quantity=req.quantity,
                        unit_price_nis=matched.price_nis,
                        line_total_nis=line_total,
                        product_url=matched.product_url or self._build_search_url(matched.barcode or matched.name),
                        status="planned",
                        note="Official daily feed price via SuperMCP; add via store search link.",
                    )
                )
            else:
                failed.append(query_str or "unknown")

        return CartFillResult(
            chain=self.chain_id,
            display_name=self.display_name,
            mode="browser_handoff",
            synced_to_store=False,
            lines=lines,
            failed_items=failed,
            estimated_subtotal_nis=round(subtotal, 2),
            checkout_url=self.storefront_url,
            cart_url=self.storefront_url,
            browser_handoff_steps=[
                f"Open {self.display_name} ({self.storefront_url}) and sign in.",
                "Use each item's product_url search link to add the exact product & quantity to your cart.",
                "Prices come from Israel's official Price Transparency Law daily feed via SuperMCP — verify final cart total before checkout.",
            ],
            warnings=[
                f"{self.display_name} is integrated read-only via SuperMCP official daily feeds (no direct cart API)."
            ],
        )

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": True,
            "chain": self.chain_id.value,
            "message": f"{self.display_name} uses SuperMCP's public official daily price feed — no login required for price comparison.",
        }


class CarrefourProvider(SuperMcpChainProvider):
    chain_id = ChainId.CARREFOUR
    display_name = "Carrefour Online (קרפור — SuperMCP)"
    service_slug = "carrefour-online"
    supermcp_chain_id = "7290055700007"
    storefront_url = "https://www.carrefour.co.il"
    search_url_template = "https://www.carrefour.co.il/search/{q}"


class HaziHinamProvider(SuperMcpChainProvider):
    chain_id = ChainId.HAZI_HINAM
    display_name = "Hazi Hinam Online (חצי חינם — SuperMCP)"
    service_slug = "hazi-hinam-online"
    supermcp_chain_id = "7290700100008"
    storefront_url = "https://shop.hazi-hinam.co.il"
    search_url_template = "https://shop.hazi-hinam.co.il/search?q={q}"
