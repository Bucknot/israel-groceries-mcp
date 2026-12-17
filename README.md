# israel-groceries-mcp

Deterministic, extensible multi-chain Israeli supermarket & specialty produce MCP server (`groceries-mcp`).

Designed for AI agent systems (Claude Desktop, Cursor, OpenClaw, Antigravity, etc.) to resolve Hebrew/English grocery lists, split fresh produce from pantry baskets, compare promo-inclusive delivered totals across 30+ Israeli chains, maintain household SKU/brand memory, and build store carts with zero LLM scraping overhead.

## Supported Chains

### Direct Supermarket Catalog & Cart Adapters
- **Rami Levy** (`rami_levy`)
- **Shufersal** (`shufersal`)
- **Tiv Taam** (`tiv_taam`)
- **Wolt Market** (`wolt_market`)
- **Victory** (`victory`)
- **Yohananof** (`yochananof`)
- **Freshmarket** (`freshmarket`)
- **Super Yuda** (`super_yuda`)

### 32-Chain Promo-Inclusive Comparison
- **SuperMCP** (`supermcp.co.il/mcp`) — adds Carrefour, Hazi Hinam, Osher Ad, Keshet Teamim, and 20+ more Israeli chains with active promotions and delivery terms.

### Specialty Fresh Produce Adapters
- **Freshuk** (`freshuk`), **Adon Leon** (`adon_leon`), **Noy HaSade** (`noy_hasade`), **Meshek Meller** (`meshek_meller`), **Tzahile** (`tzahile`), **Carmella** (`carmella`), **Shookit** (`shookit`).

## Key Capabilities

- **Batch Basket Resolution (`grocery_resolve_basket`):** Resolves an entire shopping list across chains in parallel with unit-price normalization, brand-agnostic private-label matching, barcode matching, and optional automatic fresh-produce splitting.
- **32-Chain Comparison (`grocery_compare_supermcp`):** Compresses SuperMCP's full multi-chain response into a compact, token-efficient comparison including delivery fees and promotions.
- **Cart Auditing (`grocery_audit_cart`):** Audits an existing store cart apples-to-apples against competitors (including missing items and split-order delivery fees).
- **Household Memory (`grocery_memory`):** Local SQLite memory for preferred SKUs/barcodes per chain, preferred brands, dietary flags, and cart history.
- **Optional Club Voucher Enrichment:** Integrates with a local [clubs-discount-tracking](https://github.com/Bucknot/clubs-discount-tracking) API to factor in Israeli consumer-club & credit-card vouchers.
- **Standalone Price Check CLI (`scripts/price_check.py`):** Quick single-product barcode comparison across 31 Israeli chains from the terminal.

## Installation

Requires Python 3.12 or 3.13.

```bash
git clone https://github.com/Bucknot/israel-groceries-mcp.git
cd israel-groceries-mcp

# Using uv (recommended)
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"

# Or with standard pip
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Configuration

Copy `.env.example` and adjust for your city and preferred store branches:

```bash
cp .env.example .env
```

Key environment variables:
- `GROCERIES_MCP_STATE_DIR` — directory for SQLite DB, sessions, and logs (default: `~/.local/state/groceries-mcp`)
- `GROCERIES_DEFAULT_CITY` — default city for delivery terms & SuperMCP (default: `Tel Aviv`)
- `GROCERIES_DEFAULT_LAT` / `GROCERIES_DEFAULT_LON` — coordinates for Wolt Market / local lookups
- `SUPERMCP_ENABLED` — set to `false` to disable SuperMCP comparison (default: `true`)
- `FID_DISCOUNTS_ENABLED` / `FID_API_URL` — optional club-discount API enrichment

## MCP Client Configuration

Example stdio MCP configuration (works with Claude Desktop, Cursor, OpenClaw, etc.):

```json
{
  "mcpServers": {
    "groceries-mcp": {
      "command": "/path/to/israel-groceries-mcp/.venv/bin/groceries-serve",
      "env": {
        "GROCERIES_DEFAULT_CITY": "Tel Aviv",
        "GROCERIES_MCP_STATE_DIR": "~/.local/state/groceries-mcp"
      }
    }
  }
}
```

## Companion Agent Skill

A reusable, agent-agnostic `SKILL.md` playbook is included at [`skills/israel-groceries/SKILL.md`](skills/israel-groceries/SKILL.md) so you can drop it into your agent's skills directory.

## Standalone Price Check CLI

```bash
GROCERIES_DEFAULT_CITY="תל אביב" python3 scripts/price_check.py compare "קוטג' תנובה 5%"
```

## Web UI (`webapp/`)

A bilingual (Hebrew/English) FastAPI web interface is included under [`webapp/`](webapp/) for multi-chain supermarket basket comparison, fresh produce splitting, live instant delivery comparison (Wolt Market, Wolt supermarkets, Yango Deli & Direct Express with Wolt+), product catalog bulk matching, and safe cart filling.

```bash
cd webapp
uv sync --python 3.12
uv run uvicorn app:app --host 127.0.0.1 --port 8040
```

## Running Tests

```bash
pytest -m "not live"
# Or run offline unit tests directly:
pytest tests/test_core.py tests/test_cart_audit_and_accuracy.py tests/test_cart_dedup_and_matching.py tests/test_compact_imputed_and_synonyms.py tests/test_discount_cache.py tests/test_produce_splitting_and_adapters.py tests/test_supermcp_and_observability.py tests/test_unit_price_and_brand_agnostic.py
```

## Security & Privacy

- All session tokens and household memory are stored locally in `GROCERIES_MCP_STATE_DIR` with `0700` directory permissions.
- No credentials, personal addresses, or dietary profiles are hardcoded in the repository.

## License

MIT — see [LICENSE](LICENSE).
