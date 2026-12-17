"""Deterministic Hebrew & English grocery item line parser + dietary checker."""

from __future__ import annotations

import re

from .models import ParsedGroceryItem

# Match trailing multiplier like "x2", "× 3", "*2", "2x"
_TRAILING_QTY_RE = re.compile(r"(?:\s*[x×*]\s*(\d+(?:\.\d+)?)\s*$|\s+(\d+(?:\.\d+)?)\s*[x×]\s*$)", re.IGNORECASE)
# Match leading multiplier like "2x חלב", "3 חלב", "1.5 קילו עגבניות"
_LEADING_QTY_UNIT_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*(?:[x×*]\s*|(?P<unit>ק[\"״']?ג|קילו|גרם|גר['׳]?|ליטר|מ[\"״']?ל|יח['׳]?|יחידות|אריזות|חבילות|kg|g|l|ml|pcs?|packs?)\s+)?(.+)$",
    re.IGNORECASE,
)
# Match parenthetical note at end, e.g. "ביצים L (אורגני)"
_PARENS_NOTE_RE = re.compile(r"\(([^)]{1,80})\)\s*$")

_UNIT_MAP = {
    "קג": "kg",
    'ק"ג': "kg",
    "ק״ג": "kg",
    "ק'ג": "kg",
    "קילו": "kg",
    "kg": "kg",
    "גרם": "g",
    "גר": "g",
    "גר'": "g",
    "גר׳": "g",
    "g": "g",
    "ליטר": "l",
    "l": "l",
    "מל": "ml",
    'מ"ל': "ml",
    "מ״ל": "ml",
    "ml": "ml",
    "יח": "unit",
    "יח'": "unit",
    "יח׳": "unit",
    "יחידות": "unit",
    "pc": "unit",
    "pcs": "unit",
    "אריזות": "pack",
    "חבילות": "pack",
    "pack": "pack",
    "packs": "pack",
}

# Optional meat/poultry keywords for callers that explicitly opt into vegetarian warnings
_MEAT_KEYWORDS = (
    "עוף",
    "חזה עוף",
    "שניצל עוף",
    "בקר",
    "בשר טחון",
    "סטייק",
    "אנטריקוט",
    "קבב",
    "המבורגר בקר",
    "נקניקיות",
    "פסטרמה",
    "סלמי",
    "הודו",
    "כבש",
    "chicken",
    "beef",
    "turkey",
    "pork",
    "bacon",
    "salami",
    "steak",
)

_VEG_EXCLUSIONS = (
    "טבעוני",
    "צמחוני",
    "טופו",
    "סייטן",
    "סויה",
    "מן הצומח",
    "חלב בקר",
    "חלב 3%",
    "חלב 1%",
    "טונה",
    "בבקר",
    "ארוחת בוקר",
    "תירס",
    "כרובית",
    "ברוקולי",
    "vegan",
    "vegetarian",
    "plant-based",
    "tofu",
)


def normalize_query(text: str) -> str:
    """Normalize a grocery query for memory lookup."""
    s = " ".join(text.strip().lower().split())
    s = s.replace("״", '"').replace("׳", "'")
    return s


def parse_grocery_line(raw: str) -> ParsedGroceryItem:
    """Parse a free-form Hebrew/English shopping list item into structured fields."""
    text = raw.strip()
    if not text:
        return ParsedGroceryItem(raw=raw, query="", quantity=1.0, unit="unit")

    # Strip leading bullet/checkbox chars
    text = re.sub(r"^[\-\*\•\u2022\☐\☑\✓\[\]\s]+", "", text).strip()
    notes: str | None = None
    quantity = 1.0
    unit = "unit"

    # Check trailing quantity first ("חלב 3% x2" or "ביצים L (אורגני) × 2")
    m_trail = _TRAILING_QTY_RE.search(text)
    if m_trail:
        qty_str = m_trail.group(1) or m_trail.group(2)
        try:
            quantity = max(0.1, float(qty_str))
        except ValueError:
            quantity = 1.0
        text = text[: m_trail.start()].strip()

    # Extract trailing parenthetical note
    m_note = _PARENS_NOTE_RE.search(text)
    if m_note:
        notes = m_note.group(1).strip()
        text = text[: m_note.start()].strip()

    if not m_trail:
        # Check leading quantity ("2 חלב 3%" or "1.5 קילו עגבניות")
        m_lead = _LEADING_QTY_UNIT_RE.match(text)
        if m_lead:
            qty_str = m_lead.group(1)
            raw_unit = (m_lead.group("unit") or "").strip().lower()
            rest = m_lead.group(3).strip()
            # Avoid misparsing "3% חלב" as qty=3
            if not rest.startswith("%"):
                try:
                    val = float(qty_str)
                    if val > 0:
                        if raw_unit:
                            mapped = _UNIT_MAP.get(raw_unit, "unit")
                            if mapped == "g" and val >= 50:
                                # Keep grams in query if it's a package weight (e.g. "500 גרם טחינה"),
                                # otherwise convert to kg for weighted produce
                                unit = "g"
                                quantity = 1.0
                                rest = text  # preserve full query for exact package match
                            else:
                                unit = mapped
                                quantity = val
                        else:
                            quantity = val
                        text = rest
                except ValueError:
                    pass

    return ParsedGroceryItem(
        raw=raw,
        query=text.strip(),
        quantity=quantity,
        unit=unit,
        notes=notes,
    )


def check_dietary_warning(text: str, vegetarian_household_member: bool = False) -> str | None:
    """Return a gentle warning if an item appears to contain meat/poultry (only when explicitly enabled)."""
    if not vegetarian_household_member:
        return None
    low = text.lower()
    if any(ex in low for ex in _VEG_EXCLUSIONS):
        return None
    for kw in _MEAT_KEYWORDS:
        if kw in low:
            return f"מכיל בשר/עוף ({kw})"
    return None
