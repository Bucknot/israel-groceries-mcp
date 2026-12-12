#!/usr/bin/env bash
# stdio MCP launcher for israel-groceries-mcp (groceries-mcp)
set -euo pipefail
DIR=/workspace/mcp-servers/israel-groceries-mcp
export GROCERIES_MCP_STATE_DIR="${GROCERIES_MCP_STATE_DIR:-$DIR/state}"
export FOOD_MCP_STATE_DIR="${FOOD_MCP_STATE_DIR:-$DIR/state/food-mcp}"
export GROCERIES_DEFAULT_CITY="${GROCERIES_DEFAULT_CITY:-גבעתיים}"
export GROCERIES_DEFAULT_LAT="${GROCERIES_DEFAULT_LAT:-32.0717}"
export GROCERIES_DEFAULT_LON="${GROCERIES_DEFAULT_LON:-34.8124}"
export GROCERIES_DEFAULT_LANG="${GROCERIES_DEFAULT_LANG:-he}"
export SUPERMCP_ENABLED="${SUPERMCP_ENABLED:-true}"
export FID_DISCOUNTS_ENABLED="${FID_DISCOUNTS_ENABLED:-false}"
export PYTHONUNBUFFERED=1
cd "$DIR"
exec "$DIR/.venv/bin/groceries-serve"
