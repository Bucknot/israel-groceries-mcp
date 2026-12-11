---
name: israel-groceries
description: Manage Hebrew/English grocery lists, staples, and barcode-matched price & delivery comparisons across 30+ Israeli supermarket and specialty produce chains using groceries-mcp.
---
# Israel Groceries, Multi-Chain Comparison & Cart Filling

Use `groceries-mcp__*` tools for deterministic catalog search, basket resolution, promo-inclusive 32-chain comparison, and cart filling.

## Recommended Workflow

### 1. Gather Items & Split Fresh Produce (Optional)
- Collect active shopping items (and any recurring staples list if your setup uses a task manager such as Todoist).
- To keep produce fresh and compare greengrocers separately, pass `split_produce=true` to `grocery_resolve_basket` so fresh vegetables, fruits, herbs, and mushrooms are routed to dedicated produce chains (`freshuk`, `adon_leon`, `noy_hasade`, `meshek_meller`, `tzahile`, `carmella`, `shookit`), while packaged/frozen/pantry items stay in the supermarket basket.

### 2. Batch Basket Resolution
Call `grocery_resolve_basket` once with the full list instead of searching item-by-item:

```json
{
  "items": ["גבינה צהובה עמק", "טחינה - הר הברכה", "חלב 3% x2"],
  "split_produce": true,
  "channel": "online",
  "apply_discounts": true,
  "use_memory": true,
  "check_dietary": true
}
```

### 3. 32-Chain Promo-Inclusive Comparison
Use `grocery_compare_supermcp` to compare the basket across 32 Israeli online supermarkets including active promotions and delivery fees.

### 4. Auditing an Existing Cart
When a user already built a cart on one chain and asks whether a cheaper option exists, call `grocery_audit_cart` to compare apples-to-apples against competing chains (accounting for delivery fees, missing items, and optional private-label equivalents).

### 5. Household Memory & Dietary Rules
- Save recurring brand/SKU choices via `grocery_memory` so future baskets automatically prefer the household's exact products.
- Configure any dietary flags (e.g., vegetarian, kosher, allergies) in `grocery_memory` rules rather than hardcoding them in prompts.

### 6. Quick Single-Item Price Check
For a single product lookup without building a full basket, use `grocery_search` or the bundled CLI:
```bash
python3 scripts/price_check.py compare "<product name>"
```
