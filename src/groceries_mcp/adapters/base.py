"""Abstract pluggable provider interface for Israeli supermarket chains."""

from __future__ import annotations

from abc import ABC, abstractmethod
import re
from typing import Any

from rapidfuzz import fuzz

from ..models import (
    CartFillResult,
    CartItemRequest,
    ChainCapabilities,
    ChainCategory,
    ChainId,
    ChainStatus,
    ProductMatch,
)

DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Plural/common Hebrew & English fresh produce queries -> singular/catalog forms.
# Covers vegetables, fruits, fresh herbs, and fresh mushrooms.
PRODUCE_SINGULAR_MAP: dict[str, str] = {
    # Vegetables
    "עגבניות": "עגבניה",
    "עגבניה": "עגבניה",
    "עגבנייה": "עגבניה",
    "עגבניות שרי": "עגבניות שרי",
    "שרי": "עגבניות שרי",
    "מלפפונים": "מלפפון",
    "מלפפון": "מלפפון",
    "בצל": "בצל יבש",
    "בצלים": "בצל יבש",
    "בצל יבש": "בצל יבש",
    "בצל סגול": "בצל סגול",
    "בצל ירוק": "בצל ירוק",
    "בצל לבן": "בצל לבן",
    "שום": "שום",
    "שום טרי": "שום",
    "גזר": "גזר",
    "גזרים": "גזר",
    "גמבה": "פלפל אדום",
    "גמבות": "פלפל אדום",
    "פלפל": "פלפל",
    "פלפלים": "פלפל",
    "פלפל אדום": "פלפל אדום",
    "פלפל צהוב": "פלפל צהוב",
    "פלפל ירוק": "פלפל ירוק",
    "פלפל כתום": "פלפל כתום",
    "פלפל חריף": "פלפל חריף",
    "תפוחי אדמה": "תפוח אדמה",
    "תפוח אדמה": "תפוח אדמה",
    "תפוא": "תפוח אדמה",
    "בטטות": "בטטה",
    "בטטה": "בטטה",
    "קישואים": "קישוא",
    "קישוא": "קישוא",
    "זוקיני": "זוקיני",
    "ברוקולי": "ברוקולי",
    "כרובית": "כרובית",
    "חסה": "חסה",
    "חסה ערבית": "חסה ערבית",
    "חסה אייסברג": "חסה אייסברג",
    "כרוב": "כרוב",
    "כרוב לבן": "כרוב לבן",
    "כרוב סגול": "כרוב סגול",
    "חציל": "חציל",
    "חצילים": "חציל",
    "פטריות": "פטריות",
    "פטריות שמפיניון": "פטריות שמפיניון",
    "שמפיניון": "פטריות שמפיניון",
    "פורטובלו": "פטריות פורטובלו",
    "אבוקדו": "אבוקדו",
    "סלרי": "סלרי",
    "צנונית": "צנונית",
    "צנוניות": "צנונית",
    "צנון": "צנון",
    "סלק": "סלק",
    "קולורבי": "קולורבי",
    "קולרבי": "קולורבי",
    "לפת": "לפת",
    "דלעת": "דלעת",
    "דלורית": "דלורית",
    "תרד": "תרד",
    "מנגולד": "מנגולד",
    "רוקט": "רוקט",
    "עלי בייבי": "עלי בייבי",
    "בייבי": "עלי בייבי",
    "קייל": "קייל",
    "שומר": "שומר",
    "ארטישוק": "ארטישוק",
    "אספרגוס": "אספרגוס",
    "כרישה": "כרישה",
    "במיה": "במיה",
    "שעועית ירוקה": "שעועית ירוקה",
    "אפונה טרייה": "אפונה טרייה",
    "תירס טרי": "תירס",
    "קלחי תירס": "תירס",
    # Fresh herbs
    "כוסברה": "כוסברה",
    "פטרוזיליה": "פטרוזיליה",
    "שמיר": "שמיר",
    "נענע": "נענע",
    "בזיליקום": "בזיליקום",
    "עירית": "עירית",
    "רוזמרין": "רוזמרין",
    "טימין": "טימין",
    "אורגנו טרי": "אורגנו",
    "מרווה": "מרווה",
    "ג ינג ר": "ג'ינג'ר",
    "גינגר": "ג'ינג'ר",
    "זנגביל": "ג'ינג'ר",
    # Fruits
    "בננות": "בננה",
    "בננה": "בננה",
    "תפוחים": "תפוח עץ",
    "תפוח": "תפוח עץ",
    "תפוח עץ": "תפוח עץ",
    "אגסים": "אגס",
    "אגס": "אגס",
    "ענבים": "ענבים",
    "ענבים ירוקים": "ענבים ירוקים",
    "ענבים אדומים": "ענבים אדומים",
    "לימון": "לימון",
    "לימונים": "לימון",
    "ליים": "ליים",
    "תפוז": "תפוז",
    "תפוזים": "תפוז",
    "קלמנטינה": "קלמנטינה",
    "קלמנטינות": "קלמנטינה",
    "מנדרינה": "מנדרינה",
    "מנדרינות": "מנדרינה",
    "אשכולית": "אשכולית",
    "אשכוליות": "אשכולית",
    "פומלה": "פומלה",
    "פומלית": "פומלית",
    "תות": "תות שדה",
    "תותים": "תות שדה",
    "תות שדה": "תות שדה",
    "אוכמניות": "אוכמניות",
    "פטל": "פטל",
    "דובדבן": "דובדבן",
    "דובדבנים": "דובדבן",
    "מנגו": "מנגו",
    "אבטיח": "אבטיח",
    "מלון": "מלון",
    "אפרסק": "אפרסק",
    "אפרסקים": "אפרסק",
    "נקטרינה": "נקטרינה",
    "נקטרינות": "נקטרינה",
    "שזיף": "שזיף",
    "שזיפים": "שזיף",
    "משמש": "משמש",
    "משמשים": "משמש",
    "קיווי": "קיווי",
    "אננס": "אננס",
    "רימון": "רימון",
    "רימונים": "רימון",
    "תאנה": "תאנה",
    "תאנים": "תאנה",
    "אפרסמון": "אפרסמון",
    "אפרסמונים": "אפרסמון",
    "פסיפלורה": "פסיפלורה",
    "ליצי": "ליצ'י",
    "פפאיה": "פפאיה",
    "גויאבה": "גויאבה",
    "שסק": "שסק",
    "סברס": "סברס",
    "קרמבולה": "קרמבולה",
    "פיטאיה": "פיטאיה",
    "תמרים לחים": "תמרים לחים",
    # English produce aliases
    "tomato": "עגבניה",
    "tomatoes": "עגבניה",
    "cucumber": "מלפפון",
    "cucumbers": "מלפפון",
    "banana": "בננה",
    "bananas": "בננה",
    "apple": "תפוח עץ",
    "apples": "תפוח עץ",
    "avocado": "אבוקדו",
    "avocados": "אבוקדו",
    "carrot": "גזר",
    "carrots": "גזר",
    "onion": "בצל יבש",
    "onions": "בצל יבש",
    "garlic": "שום",
    "potato": "תפוח אדמה",
    "potatoes": "תפוח אדמה",
    "sweet potato": "בטטה",
    "zucchini": "קישוא",
    "broccoli": "ברוקולי",
    "cauliflower": "כרובית",
    "lettuce": "חסה",
    "cabbage": "כרוב",
    "eggplant": "חציל",
    "mushrooms": "פטריות",
    "spinach": "תרד",
    "pepper": "פלפל",
    "peppers": "פלפל",
    "grapes": "ענבים",
    "pear": "אגס",
    "pears": "אגס",
    "lemon": "לימון",
    "lemons": "לימון",
    "orange": "תפוז",
    "oranges": "תפוז",
    "strawberries": "תות שדה",
    "blueberries": "אוכמניות",
    "mango": "מנגו",
    "watermelon": "אבטיח",
    "melon": "מלון",
    "peach": "אפרסק",
    "plum": "שזיף",
    "kiwi": "קיווי",
    "cilantro": "כוסברה",
    "parsley": "פטרוזיליה",
    "mint": "נענע",
    "basil": "בזיליקום",
}

# Words that indicate a processed/derivative/non-produce product when the user asked for fresh produce.
_PROCESSED_DERIVATIVE_WORDS = (
    "מרוסק",
    "רסק",
    "בחומץ",
    "במלח",
    "במי מלח",
    "כבוש",
    "חמוץ",
    "חמוצ",
    "קורנישון",
    "משקה",
    "מיץ",
    "תרכיז",
    "ויטמינצ",
    "תירוש",
    "סירופ",
    "נקטר",
    "ריבה",
    "קונפיטורה",
    "ממרח",
    "בטעם",
    "דיאודורנט",
    "דאודורנט",
    "מסטיק",
    "מנטוס",
    "צ'יפס",
    "ציפס",
    "צ יפס",
    "תפוצ'יפס",
    "תפוציפס",
    "תפוצ יפס",
    "ויניגרט",
    "קראנצ",
    "קראנץ",
    "חטיף",
    "מסוכר",
    "מיובש",
    "יבשים",
    "שימורים",
    "משומר",
    "מחית",
    "גרבר",
    "פאוץ",
    "יוגורט",
    "דניאלה",
    "מעדן",
    "גבינה",
    "גבינת",
    "גלידה",
    "שוקולד",
    "עוגה",
    "עוגת",
    "עוגיות",
    "סבון",
    "שמפו",
    "מרכך",
    "קרם",
    "ספריי",
    "רולאון",
    "מגבונים",
    "חזה",
    "הודו",
    "עוף",
    "סלמי",
    "נקניק",
    "פסטרמה",
    "קפוא",
    "מוקפא",
    "סלט",
    "רוטב",
    "קטשופ",
    "מרק",
    "שמן",
    "חומץ",
    "תה",
    "חליטה",
    "אבקת",
    "אבקה",
    "גבישי",
    "כתוש",
    "טחון",
    "גרוס",
    "תבלין",
    "תיבול",
    "מטוגן",
    "מבושל",
    "מקולפות",
    "פסטה",
    "אטריות",
    "פירה",
    "פלפל שחור",
    "פלפל לבן",
    "פלפל אנגלי",
    "frozen",
    "juice",
    "sauce",
    "paste",
    "oil",
    "chips",
    "dried",
    "canned",
    "powder",
    "tea",
    "soap",
    "shampoo",
)

# Store private-label GS1 prefixes (exclusive to a single chain — never lock other chains to these barcodes).
STORE_PRIVATE_LABEL_PREFIXES: dict[str, str] = {
    "7296073": "shufersal",
}


def ean13_checksum_valid(barcode: str) -> bool:
    """Return True if `barcode` is a 13-digit string with a valid GS1 mod-10 check digit."""
    if len(barcode) != 13 or not barcode.isdigit():
        return False
    total = sum((int(d) if idx % 2 == 0 else int(d) * 3) for idx, d in enumerate(barcode[:12]))
    check = (10 - (total % 10)) % 10
    return check == int(barcode[12])


def infer_barcode_from_shufersal_sku(sku: str | None, *, selling_method: str = "unit") -> str | None:
    """Extract or expand a GS1 barcode from a Shufersal `P_<digits>` catalog code.

    Shufersal stores historical Israeli barcodes (`7290000...` / `729000...`) with the leading
    `729000...` prefix stripped (e.g. `P_523224` -> `7290000523224`, `P_4122270` -> `7290004122270`).
    Short 5-7 digit codes on unit products are expanded only when the resulting 13-digit Israeli
    EAN passes the exact GS1 mod-10 check-digit test.
    """
    if not sku:
        return None
    s = sku.strip()
    if not s.startswith("P_"):
        return None
    digits = s[2:]
    if not digits.isdigit():
        return None
    if len(digits) >= 8:
        return digits
    if selling_method != "weight" and 5 <= len(digits) <= 7:
        cand = "729" + digits.zfill(10)
        if ean13_checksum_valid(cand):
            return cand
    return None


def barcodes_equal(bc_a: str | None, bc_b: str | None) -> bool:
    """Compare two GS1/UPC barcodes tolerating leading-zero padding (e.g. 11-digit vs 12/13-digit UPC)."""
    if not bc_a or not bc_b:
        return False
    da = re.sub(r"\D+", "", str(bc_a))
    db = re.sub(r"\D+", "", str(bc_b))
    if not da or not db:
        return False
    if da == db:
        return True
    sa = da.lstrip("0")
    sb = db.lstrip("0")
    return len(sa) >= 8 and sa == sb


def is_store_private_label_barcode(barcode: str | None) -> str | None:
    """Return the owning chain_id if `barcode` belongs to a known store private-label GS1 prefix."""
    if not barcode:
        return None
    bc = re.sub(r"\D+", "", str(barcode))
    if len(bc) < 8:
        return None
    for prefix, chain_id in STORE_PRIVATE_LABEL_PREFIXES.items():
        if bc.startswith(prefix):
            return chain_id
    return None


# Modifier/packaging words that should NOT by themselves qualify a completely different product category
# (e.g. "חמאה מהדרין" must NOT match "חזה עוף טרי ארוז מהדרין" just because "מהדרין" matched).
_NON_IDENTITY_MODIFIERS = {
    "מהדרין",
    "כשר",
    "למהדרין",
    "בצנצנת",
    "צנצנת",
    "לחיץ",
    "בקבוק",
    "מארז",
    "בשקית",
    "פרוס",
    "פרוסה",
    "פרוסות",
    "דק",
    "דקות",
    "גדול",
    "גדולה",
    "קטן",
    "קטנה",
    "לבן",
    "לבנה",
    "ללא",
    "תוספת",
    "סוכר",
    "טעם",
    "בטעם",
    "מילוי",
    "במילוי",
    "טבעי",
    "אורגני",
    "אורגנית",
    "ללג",
    "קפוא",
    "מוקפא",
    "מבושל",
    "מבושלת",
    "מבושלות",
    "ניחוח",
    "שכבות",
}

# Generic size/unit/packaging/filler tokens that should NOT penalize shorter private-label titles
# (e.g. "חלב טרי 3% רמי לוי" vs "חלב בקרטון 3% שומן", or "משקה סויה ללא סוכר" vs "משקה סויה ללא תוספת סוכר").
_GENERIC_TOKENS = {
    "גרם",
    "גר",
    "קג",
    "קילו",
    "ליטר",
    "מל",
    "יח",
    "יחידות",
    "אריזה",
    "חבילה",
    "שקית",
    "קופסא",
    "גביע",
    "מארז",
    "בקבוק",
    "בקרטון",
    "קרטון",
    "תוספת",
    "שומן",
    "ניחוח",
    "בניחוח",
    "בריח",
    "טעם",
    "בטעם",
    "מידה",
    "שלב",
    "טרי",
    "טרייה",
    "טריות",
    "טריים",
    "של",
    "עם",
    "g",
    "kg",
    "l",
    "ml",
    "pcs",
}

# Umbrella product hypernyms that are too vague to search by text without a subtype/ingredient or barcode
# (e.g. cart titles like "ממרח בצנצנת", "ממרח לחיץ", "רוטב בבקבוק", "חטיף במארז").
_UMBRELLA_HYPERNYMS = {
    "ממרח",
    "ממרחים",
    "רוטב",
    "חטיף",
    "חטיפים",
    "משקה",
    "סלט",
    "מעדן",
    "תבלין",
    "מנה",
    "תערובת",
}
_SIZE_CONTEXT_TOKENS = {"מידה", "שלב", "שכבות", "מספר"}
_SECONDARY_PREP_TOKENS = {"עם", "בטעם", "טעם", "במילוי", "מילוי", "בציפוי", "ציפוי", "בניחוח", "בריח", "בתוספת"}


def is_underspecified_cart_title(query: str) -> bool:
    """Return True when a cart title has no specific subtype/ingredient beyond an umbrella noun + packaging."""
    q_clean = normalize_search_query(query).lower()
    if not q_clean:
        return True
    core = [
        t
        for t in q_clean.split()
        if t not in _GENERIC_TOKENS
        and t not in _NON_IDENTITY_MODIFIERS
        and not t.isdigit()
        and not t.endswith("%")
        and not (len(t) > 2 and t.startswith("ב") and t[1:] in _GENERIC_TOKENS)
    ]
    return len(core) == 0 or (len(core) == 1 and core[0] in _UMBRELLA_HYPERNYMS)

_PUNCT_RE = re.compile(r"[\-–—/\\,;:()\[\]\"״'׳]+")

# Common Hebrew spelling variants where Israeli supermarket catalogs index the plene (כתיב מלא) form.
_HEBREW_SPELLING_FIXES: dict[str, str] = {
    "פרכיות": "פריכיות",
}


def normalize_search_query(query: str) -> str:
    """Clean punctuation (e.g. 'טחינה - הר הברכה' -> 'טחינה הר הברכה') for catalog APIs."""
    cleaned = _PUNCT_RE.sub(" ", query.strip())
    tokens = [_HEBREW_SPELLING_FIXES.get(t, t) for t in cleaned.split()]
    return " ".join(tokens)


_PRODUCE_QUALIFIER_WORDS = {
    "טרי", "טרייה", "טריות", "טריים", "אורגני", "אורגנית", "אורגניים", "אורגניות",
    "ישראלי", "ישראלית", "אשכולות", "חממה", "גדול", "גדולים", "גדולה", "גדולות",
    "קטן", "קטנים", "קטנה", "קטנות", "מתוק", "מתוקים", "מתוקה", "אדום", "אדומים",
    "ירוק", "ירוקים", "צהוב", "צהובים", "כתום", "סגול", "לבן", "בייבי", "מובחר",
    "צרור", "סלסלה", "מארז", "שקית", "קילו", "קג", "חצי",
}


def produce_singular_query(query: str) -> str | None:
    """Return a catalog-friendly singular query if `query` is a known fresh produce item."""
    q = normalize_search_query(query).lower()
    if not q:
        return None
    if q in PRODUCE_SINGULAR_MAP:
        return PRODUCE_SINGULAR_MAP[q]
    # Strip freshness/color/packaging adjectives like "טריות" / "אורגני" / "צרור"
    parts = [p for p in q.split() if p not in {"טרי", "טרייה", "טריות", "טריים", "אורגני", "אורגנית", "אורגניים", "אורגניות", "צרור", "סלסלה"}]
    base = " ".join(parts)
    if base in PRODUCE_SINGULAR_MAP:
        return PRODUCE_SINGULAR_MAP[base]
    # Check multi-word / leading produce phrase (e.g. "תפוחי עץ פינק ליידי", "עגבניות שרי תמר", "ענבים ירוקים ללא חרצנים")
    # Strip trailing qualifiers or match longest known produce key at start/within tokens
    if len(parts) >= 2:
        for n in (2, 1):
            prefix = " ".join(parts[:n])
            if prefix in PRODUCE_SINGULAR_MAP:
                return PRODUCE_SINGULAR_MAP[prefix]
    return None


def is_fresh_produce_query(query: str) -> bool:
    """True when the query refers to fresh produce (not a processed derivative like רסק עגבניות)."""
    q = normalize_search_query(query).lower()
    if not q:
        return False
    # Check processed/non-produce guards first (both substring and phrase guards)
    for w in _PROCESSED_DERIVATIVE_WORDS:
        if w in q:
            return False
    # Exception: "תמרים" alone without "לחים" is usually dried dates (supermarket), while "תמרים לחים" is fresh produce
    if "תמרים" in q and "לחים" not in q:
        return False
    # Exception: "בצל יבש" IS fresh dry onion (not a processed dried food)
    return produce_singular_query(query) is not None


def classify_basket_items(raw_items: list[Any]) -> tuple[list[Any], list[Any]]:
    """Deterministically split raw shopping lines (strings or structured dicts) into (supermarket_items, produce_items).

    Fresh vegetables, fruits, fresh herbs, and fresh mushrooms (even from Staples) are routed
    to `produce_items`; processed derivatives (e.g. רסק עגבניות, שמן זית, מלפפון חמוץ) stay
    in `supermarket_items`.
    """
    from ..parser import parse_grocery_line

    supermarket: list[Any] = []
    produce: list[Any] = []
    for raw in raw_items:
        if isinstance(raw, dict):
            if raw.get("is_produce") is True:
                produce.append(raw)
                continue
            if raw.get("is_produce") is False:
                supermarket.append(raw)
                continue
            text = str(raw.get("query") or raw.get("name") or "").strip()
            if not text and not raw.get("barcode") and not raw.get("gtin") and not raw.get("sku"):
                continue
            parsed = parse_grocery_line(text) if text else None
            if parsed and parsed.query and is_fresh_produce_query(parsed.query):
                produce.append(raw)
            else:
                supermarket.append(raw)
            continue
        if not raw or not str(raw).strip():
            continue
        parsed = parse_grocery_line(str(raw))
        if parsed.query and is_fresh_produce_query(parsed.query):
            produce.append(raw)
        else:
            supermarket.append(raw)
    return supermarket, produce


_FINAL_HEB_TRANS = str.maketrans("םןץףך", "מנצפכ")


def _norm_heb_finals(s: str) -> str:
    return s.translate(_FINAL_HEB_TRANS)


def _token_matches_text(token: str, text_tokens: list[str], full_text: str) -> bool:
    """Check whether a meaningful Hebrew/English query token is present in candidate text."""
    if not token:
        return True
    if token.isdigit():
        return token in text_tokens or any(
            tt in (f"מידה{token}", f"שלב{token}", f"{token}שכבות") for tt in text_tokens
        )
    tok_n = _norm_heb_finals(token)
    full_n = _norm_heb_finals(full_text)
    if tok_n in full_n:
        return True
    # Handle Hebrew definite article prefix ה (e.g. הברכה <-> ברכה, העמק <-> עמק)
    if len(tok_n) >= 4 and tok_n.startswith("ה") and tok_n[1:] in full_n:
        return True
    if len(tok_n) >= 3 and ("ה" + tok_n) in full_n:
        return True
    # Handle common Hebrew plural/singular endings (בננות <-> בננה, עגבניות <-> עגבניה, מלפפונים <-> מלפפון)
    stems = {tok_n}
    if tok_n.endswith("יות") and len(tok_n) >= 5:
        stems.add(tok_n[:-3] + "יה")
        stems.add(tok_n[:-3] + "י")
    elif tok_n.endswith("ות") and len(tok_n) >= 4:
        stems.add(tok_n[:-2] + "ה")
        stems.add(tok_n[:-2])
    elif tok_n.endswith("ימ") and len(tok_n) >= 4:
        stems.add(tok_n[:-2])
    elif tok_n.endswith("ה") and len(tok_n) >= 4:
        stems.add(tok_n[:-1] + "ות")
    for st in stems:
        if len(st) >= 3 and st in full_n:
            return True
    # Allow slight spelling differences only for longer tokens (>= 6 chars, same starting letter)
    # so short unrelated words like "ענבים" (grapes) never fuzzy-match "עבים" (thick skewers).
    if len(tok_n) >= 6:
        for tt in text_tokens:
            tt_n = _norm_heb_finals(tt)
            if len(tt_n) >= 5 and tt_n[0] == tok_n[0] and fuzz.ratio(tok_n, tt_n) >= 86.0:
                return True
    return False


def score_product_match(
    query: str,
    product_name: str,
    *,
    brand: str | None = None,
    preferred_brand: str | None = None,
    exact_barcode: bool = False,
    selling_method: str | None = None,
) -> float:
    """Compute a 0..100 relevance score for a candidate supermarket product."""
    if exact_barcode:
        return 100.0
    q_clean = normalize_search_query(query).lower()
    name_clean = normalize_search_query(product_name).lower()
    if not q_clean or not name_clean:
        return 0.0

    brand_clean = normalize_search_query(brand or "").lower()
    full_text = f"{name_clean} {brand_clean}".strip()
    text_tokens = full_text.split()

    # Base fuzzy score: blend token_set, partial, and token_sort so concise exact matches beat long derivatives
    base = (
        0.40 * fuzz.token_set_ratio(q_clean, name_clean)
        + 0.30 * fuzz.partial_ratio(q_clean, name_clean)
        + 0.30 * fuzz.token_sort_ratio(q_clean, name_clean)
    )

    # Exact or near-exact short name bonus (e.g. "בננה" vs "בננה" beats "דניאלה תות בננה 88 גרם")
    singular_q = produce_singular_query(q_clean)
    if name_clean == q_clean or (singular_q and name_clean == singular_q):
        base = max(base, 98.0)

    # Meaningful token coverage check (prevents "קוטג 250 גרם" -> "סלמי 250 גרם" and "גבינה צהובה עמק" -> "נעם").
    # Preserve standalone numbers when paired with size/stage/ply markers (e.g. "מידה 4", "שלב 1", "3 שכבות")
    # while skipping pure pack-weight/volume numbers (e.g. "250 גרם").
    raw_q_split = q_clean.split()
    q_tokens: list[str] = []
    for idx, t in enumerate(raw_q_split):
        if t in _GENERIC_TOKENS:
            continue
        # "אבקת" is redundant ONLY before inherently powdered drink/cocoa nouns ("אבקת קקאו", "אבקת שוקולית"),
        # NOT before "סוכר" / "כביסה" / "שום" / "אפייה" / "מרק" where powder changes the product completely.
        if t == "אבקת" and idx + 1 < len(raw_q_split) and raw_q_split[idx + 1] in ("קקאו", "שוקולית"):
            continue
        if t.isdigit():
            prev_tok = raw_q_split[idx - 1] if idx > 0 else ""
            next_tok = raw_q_split[idx + 1] if idx + 1 < len(raw_q_split) else ""
            if prev_tok in _SIZE_CONTEXT_TOKENS or next_tok in _SIZE_CONTEXT_TOKENS:
                q_tokens.append(t)
            continue
        q_tokens.append(t)

    if q_tokens:
        matched_tokens = [t for t in q_tokens if _token_matches_text(t, text_tokens, full_text)]
        coverage = len(matched_tokens) / len(q_tokens)
        # If query has a produce synonym/singular mapping (e.g. "גמבה" -> "פלפל אדום"),
        # also evaluate coverage against the mapped produce term so synonyms aren't penalized.
        if singular_q and singular_q != q_clean:
            sq_tokens = [
                t for t in singular_q.split()
                if t not in _GENERIC_TOKENS and not t.isdigit()
            ]
            if sq_tokens:
                sq_matched = [t for t in sq_tokens if _token_matches_text(t, text_tokens, full_text)]
                coverage = max(coverage, len(sq_matched) / len(sq_tokens))

        core_tokens = [
            t for t in q_tokens
            if t not in _NON_IDENTITY_MODIFIERS and not t.endswith("%") and not t.isdigit()
        ]
        if coverage == 0.0:
            # Zero meaningful tokens matched (e.g., deodorant "בנות" for "בננות", salami for cottage cheese)
            base = min(base, 25.0)
        elif coverage >= 1.0:
            # Guard against secondary-ingredient / flavor matches where the query's head noun only appears
            # after an unrequested preposition (e.g. "דבש" -> "חרדל עם דבש", "יוגורט יווני" -> "עוגיות במילוי יוגורט יווני").
            raw_name_tokens = name_clean.split()
            head_tok = core_tokens[0] if core_tokens else q_tokens[0]
            head_positions = [
                i for i, nt in enumerate(raw_name_tokens)
                if _token_matches_text(head_tok, [nt], nt)
            ]
            only_after_secondary_prep = bool(head_positions) and all(
                any(
                    pt in _SECONDARY_PREP_TOKENS and pt not in raw_q_split
                    for pt in raw_name_tokens[max(0, pos - 2):pos]
                )
                for pos in head_positions
            )
            name_meaningful = [nt for nt in raw_name_tokens if nt not in _GENERIC_TOKENS]
            head_near_front = any(
                _token_matches_text(head_tok, [nt], nt)
                for nt in name_meaningful[:3]
            )
            if only_after_secondary_prep:
                base = min(base, 55.0)
            elif head_near_front:
                # All meaningful query tokens are present and head product noun aligns near the front
                # (e.g. "חלב טרי 3% 1 ליטר רמי לוי" for "חלב בקרטון 3% שומן").
                meaningful_q = " ".join(q_tokens)
                ts_meaningful = fuzz.token_set_ratio(meaningful_q, full_text)
                if ts_meaningful >= 85.0:
                    base = max(base, 74.0)
        elif coverage < 1.0:
            # Some meaningful tokens missing (e.g., brand "עמק" or "הברכה" or "תנובה" or "לילי" missing)
            missing_ratio = 1.0 - coverage
            base -= 35.0 * missing_ratio
            if len(q_tokens) >= 2 and coverage < 0.75:
                base = min(base, 52.0)
            elif len(q_tokens) >= 2:
                # Even 1 missing qualifier/brand token out of 3-4 should stay below confident threshold (65)
                base = min(base, 58.0)

        # Core product identity guard: if the query has core product nouns (not just modifiers like
        # "מהדרין", "בצנצנת", "לחיץ", "מארז") and NONE of the core nouns matched (and produce synonym
        # mapping didn't already match 100%), reject strictly (< 38) so "חמאה מהדרין" never matches
        # "חזה עוף מהדרין" and "ממרח בצנצנת" never matches "עדשי שוקולד בצנצנת".
        if coverage < 1.0 and core_tokens:
            core_matched = [t for t in core_tokens if _token_matches_text(t, text_tokens, full_text)]
            if not core_matched:
                base = min(base, 32.0)
            elif len(core_tokens) >= 2 and core_tokens[0] not in core_matched:
                # Primary head noun missing (e.g., "חטיף תמר חמאת בוטנים" matching plain "חמאת בוטנים",
                # or "חמאה מהדרין" missing "חמאה"). Penalize strongly so unrelated products stay below 38.
                if not any(h in core_matched for h in core_tokens[:2]):
                    base = min(base, 35.0)
                elif len(core_matched) / len(core_tokens) <= 0.5:
                    base = min(base, 36.0)

    # Fresh produce guard: boost weighted fresh produce, heavily penalize processed derivatives
    if is_fresh_produce_query(q_clean):
        raw_name_low = (product_name or "").lower()
        if any(w in name_clean or w in raw_name_low for w in _PROCESSED_DERIVATIVE_WORDS):
            base -= 45.0
        elif selling_method == "weight":
            base = min(100.0, base + 12.0)

    # Fresh eggs guard: prevent "ביצים" / "ביצים L" from matching egg noodles, Kinder eggs, or gloves
    if any(tok in ("ביצים", "ביצה") for tok in q_clean.split()):
        egg_junk = (
            "אטריות", "איטריות", "נודלס", "פתיתי", "פתיתים", "קינדר", "הפתעה", "שוקולד", "כפפות",
            "קנלוני", "פסטה", "רביולי", "ניוקי", "פפרדלה", "טליאטלה", "ספגטי", "מקרוני", "לזניה",
        )
        if any(w in name_clean for w in egg_junk) and not any(w in q_clean for w in egg_junk):
            base -= 50.0

    # Category guards for common Hebrew grocery traps observed in real baskets:
    # 1) Plain butter ("חמאה") must not match nut butters or meat/chicken
    if "חמאה" in q_clean.split() and not any(w in q_clean for w in ("בוטנים", "שקדים", "קוקוס")):
        if any(w in name_clean for w in ("עוף", "שניצל", "בוטנים", "שקדים", "קוקוס", "כוסברה", "פטרוזיליה")):
            base = min(base, 25.0)
    # 2) Cocoa powder ("קקאו" / "אבקת קקאו") must not match chocolate biscuits/cookies/hazelnut spreads
    if "קקאו" in q_clean.split() and not any(w in q_clean for w in ("עוגיות", "ביסקוויט", "ממרח", "שוקולד", "ופל")):
        if any(w in name_clean for w in ("ממרח", "עוגיות", "ביסקוויט", "ופל", "אגוזי")) or (
            name_clean.split() and name_clean.split()[0] not in ("קקאו", "אבקת") and "אבקת קקאו" not in name_clean
        ):
            base = min(base, 30.0)
    # 3) Date snack ("חטיף תמר" / "חטיפי תמר") must not match jars of plain peanut butter
    if any(w in q_clean for w in ("תמר", "תמרים")) and not any(w in name_clean for w in ("תמר", "תמרים")):
        base = min(base, 30.0)
    # 4) Plain snacks/grains (rice cakes, crackers, cornflakes) must not match chocolate-coated kids variants
    if any(w in q_clean for w in ("פריכיות", "קרקר", "קורנפלקס")) and not any(w in q_clean for w in ("שוקולד", "קקאו", "ציפוי")):
        if any(w in name_clean for w in ("בציפוי", "מצופים", "שוקולד")):
            base -= 35.0

    # Unwanted format/variant guards when user did NOT ask for them
    if any(w in name_clean for w in ("תרסיס", "ספריי")) and not any(w in q_clean for w in ("תרסיס", "ספריי")):
        base -= 35.0
    if any(w in name_clean for w in ("חריף", "פיקנטי")) and not any(w in q_clean for w in ("חריף", "פיקנטי")):
        base -= 25.0
    if "חמוצה" in q_clean and any(w in name_clean for w in ("מתוקה", "להקצפה", "לבישול")):
        base -= 40.0

    if preferred_brand:
        pb = normalize_search_query(preferred_brand).lower()
        if pb:
            pb_tokens = [t for t in pb.split() if t not in _GENERIC_TOKENS]
            if pb_tokens and all(_token_matches_text(t, text_tokens, full_text) for t in pb_tokens):
                # Boost only when the product itself actually matched; never floor wrong products/flavors to 62!
                if base >= 45.0:
                    base = min(100.0, base + 12.0)
            else:
                # Preferred brand explicitly requested but absent -> keep < 40 so never silently substituted,
                # while staying >= 20 so candidates surface in rejected_candidates / items_to_judge.
                base = min(base, 38.0)

    return round(min(100.0, max(0.0, base)), 1)


# Known Israeli grocery brands (normalized without quotes/punctuation) for brand-vs-unbranded detection.
_KNOWN_BRANDS: tuple[str, ...] = (
    # Dairy & refrigerated
    "תנובה", "שטראוס", "טרה", "יטבתה", "עמק", "טל העמק", "נעם", "סקי", "סימפוניה",
    "פילדלפיה", "נפוליאון", "דנונה", "מולר", "מילקי", "אקטימל", "דניאלה", "אלפרו",
    "מחלבות גד", "גד", "צוריאל", "משק צוריאל", "גבינות השומרון", "רמת הגולן",
    # Pantry, snacks, coffee, drinks
    "אסם", "עלית", "תלמה", "היינץ", "יכין", "סוגת", "שקדיה", "בית השיטה", "סטארקיסט",
    "ריו מארה", "הר הברכה", "הר ברכה", "אחווה", "אחוה", "בארכה", "זיתא", "יד מרדכי",
    "טייסטרס צויס", "טייסטרס צויז", "טייסטרס", "נסקפה", "גייקובס", "לנדוור",
    "שוקולית", "תפוציפס", "במבה", "ביסלי", "דוריטוס", "קלוגס", "ברילה", "פריגת",
    "קוקה קולה", "פפסי", "נביעות", "מי עדן", "עין גדי", "ויטמינציק", "הלמנס",
    "קנור", "מאסטר שף", "מזרח ומערב", "מוטי", "אנגל", "ברמן", "דוידוביץ", "קורנפלקס של אלופים",
    "אלופים", "פאם", "סבא חביב", "טבעול", "זוגלובק", "מעדנות",
    "שקד תבור", "פיטנס", "נסטלה", "סנפרוסט", "דגש", "מלח הארץ", "נובינובי", "שדה יהודה",
    # Baby, paper, household, personal care
    "האגיס", "פמפרס", "לילי", "מולט", "קלינקס", "סנו", "פיניש", "פיירי", "אריאל",
    "פרסיל", "טייד", "בדין", "מקסימה", "קולגייט", "דאב", "קרליין", "פנטן",
    "ניוואה", "קמיל בלו",
    # Store private labels (only when explicitly written by user)
    "שופרסל", "רמי לוי", "קרפור", "טיב טעם", "ויקטורי", "יוחננוף",
    # Common English brand spellings
    "heinz", "tnuva", "strauss", "tara", "osem", "elite", "alpro", "huggies",
    "pampers", "kleenex", "lily", "starkist", "barilla", "nescafe", "taster",
    "actimel", "kellogg", "fairy", "finish", "sano", "dove",
)

_PACK_SIZE_RE = re.compile(
    r"(?:(\d+(?:\.\d+)?)\s*[*xX×]\s*)?(\d+(?:\.\d+)?)\s*"
    r"(ק[\"״']?ג|קילו|גרם|גר'?|ג[\"״']?(?=\s|$)|ליטר|לי(?=\s|$)|מ[\"״']?ל|מל(?=\s|$)|"
    r"יח(?:ידות)?'?|גליל(?:ים)?|kg|g|l|ml|pcs|rolls?)\b",
    re.IGNORECASE,
)


def detect_specified_brand(query: str, *, preferred_brand: str | None = None) -> str | None:
    """Return the brand name if explicitly requested in `query` or `preferred_brand`, else None.

    Used to decide whether cross-chain comparison should lock to the exact branded barcode
    (brand specified) or remain brand-agnostic so each chain's cheapest valid product wins.
    """
    if preferred_brand and preferred_brand.strip():
        return preferred_brand.strip()
    q_norm = normalize_search_query(query).lower()
    if not q_norm:
        return None
    q_tokens = q_norm.split()
    q_padded = f" {q_norm} "
    for brand in _KNOWN_BRANDS:
        b_norm = normalize_search_query(brand).lower()
        if not b_norm:
            continue
        if " " in b_norm:
            if f" {b_norm} " in q_padded:
                return brand
        else:
            if b_norm in q_tokens:
                return brand
    return None


_SUB_NOISE_WORDS: frozenset[str] = frozenset({
    "קרטון", "בקרטון", "פקק", "בקופסה", "קופסה", "ארוזות", "ארוז", "ארוזים",
    "פרוס", "פרוסות", "פרוסים", "בקטנה", "שקית", "בשקית", "בקבוק", "בבקבוק",
    "מארז", "יחידות", "יחידה", "יח", "גביע", "בגביע", "פחית", "בפחית",
    "שלישיה", "שלישייה", "רביעיה", "רביעייה", "שישיה", "שישייה", "זוג",
    "בפיקוח", "מפוקח", "מהדרין", "בדץ", "כשר", "קלאסי", "קלאסית", "עדין",
    "עדינה", "דק", "דקות", "גדול", "גדולה", "קטן", "קטנה", "משפחתי", "משפחתית",
    "שחור", "אחיד", "טרי", "טריה", "טרייה", "xl", "xxl", "l", "m", "s",
})

_SUB_SIZE_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*[*xX×]\s*)?\d+(?:\.\d+)?\s*"
    r"(?:גרם|גר'?|ג'?|ק[\"״']?ג|קג|קילו|ליטר|לי|ל'?|מ[\"״']?ל|מל|יח(?:ידות)?'?|גליל(?:ים)?|kg|g|ml|l|pcs)\b",
    re.IGNORECASE,
)


def build_substitute_queries(
    query: str,
    *,
    generic_query: str | None = None,
    specified_brand: str | None = None,
) -> list[str]:
    """Produce 1-2 progressively cleaner core queries for finding in-stock similar items
    when an exact catalog product is out of stock or not carried at a store.

    Example:
      - 'חלב קרטון+פקק 3% תנובה 1 ליטר' -> ['חלב 3%', 'חלב']
      - 'ביצים ארוזות XL 12יחידות' -> ['ביצים']
      - 'לחם שחור פרוס 900 גרם' -> ['לחם']
      - 'גבינה עמק פרוס בקופסה 28% 200 גרם' -> ['גבינה 28%', 'גבינה צהובה']
    """
    out: list[str] = []
    seen: set[str] = set()
    orig_low = " ".join((query or "").lower().split())

    def _add(cand: str) -> None:
        c = " ".join(cand.split()).strip(" -–|,+")
        if len(c) >= 2 and c.lower() != orig_low and c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)

    # If caller provided a clean, short generic_query (e.g. "קוטג' 5%"), prioritize it first
    if generic_query:
        gen_clean = " ".join(_SUB_SIZE_RE.sub(" ", generic_query).split())
        gen_toks = [t for t in re.sub(r"[+/|()\[\],–—\-]+", " ", gen_clean).split() if t]
        if gen_toks and len(gen_toks) <= 3 and not any(t.lower() in _SUB_NOISE_WORDS for t in gen_toks):
            _add(gen_clean)

    base_src = (generic_query or query or "").strip()
    if specified_brand:
        base_src = re.sub(re.escape(specified_brand), " ", base_src, flags=re.IGNORECASE)
    # Also strip any known brand embedded in base_src
    embedded_brand = detect_specified_brand(base_src)
    if embedded_brand:
        base_src = re.sub(re.escape(embedded_brand), " ", base_src, flags=re.IGNORECASE)

    # Clean punctuation, '+' connectors, pack sizes, and packaging noise (keep Hebrew geresh like קוטג')
    cleaned = re.sub(r"[+/|()\[\],–—\-]+", " ", base_src)
    cleaned = _SUB_SIZE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[\"״]+", "", cleaned)
    raw_toks = [t for t in cleaned.split() if t]

    core_toks: list[str] = []
    for t in raw_toks:
        tl = t.lower()
        if tl in _SUB_NOISE_WORDS:
            continue
        if tl.isdigit():
            continue
        core_toks.append(t)

    # Query 1: clean core tokens (up to 3 words, keeping fat % like "3%" or "5%" or "28%")
    if core_toks:
        q1 = " ".join(core_toks[:3])
        _add(q1)

        # Special helpful Israeli category refinement: "גבינה 28%" -> also try "גבינה צהובה"
        if core_toks[0] == "גבינה" and any(t.endswith("%") and t in ("28%", "22%", "15%", "9%") for t in core_toks):
            _add("גבינה צהובה")

        # Query 2: head noun(s) without % or modifiers if q1 had > 1 token
        noun_toks = [t for t in core_toks if not t.endswith("%")]
        if noun_toks:
            q2 = " ".join(noun_toks[:2]) if len(noun_toks) >= 2 and len(" ".join(noun_toks[:2])) <= 18 else noun_toks[0]
            _add(q2)
            if len(noun_toks) >= 2:
                _add(noun_toks[0])

    # Include generic_query itself if distinct and short
    if generic_query:
        gen_short = _SUB_SIZE_RE.sub(" ", generic_query)
        _add(gen_short)

    return out[:2]


def _uom_to_base(value: float, uom: str) -> tuple[float | None, str | None]:
    """Convert (value, uom) into (base_quantity, base_unit) where base_unit is '100g' | '100ml' | 'unit'."""
    if value <= 0:
        return None, None
    u = re.sub(r"[\"'״׳.\s]+", "", (uom or "").lower())
    if u in ("kg", "kgm", "קג", "קילו", "קילוגרם", "kilogram", "kilograms"):
        return value * 1000.0, "100g"
    if u in ("g", "gr", "grm", "gram", "grams", "גרם", "גר", "ג"):
        return value, "100g"
    if u in ("l", "lt", "ltr", "liter", "liters", "litre", "ליטר", "לי", "ל"):
        return value * 1000.0, "100ml"
    if u in ("ml", "mlt", "milliliter", "milliliters", "מל"):
        return value, "100ml"
    if u in ("unit", "units", "pcs", "pc", "ea", "each", "יח", "יחידה", "יחידות", "גליל", "גלילים", "roll", "rolls"):
        return value, "unit"
    return None, None


def compute_unit_price(
    price_nis: float,
    *,
    name: str = "",
    weight_value: float | str | None = None,
    weight_uom: str | None = None,
    weight_text: str | None = None,
    selling_method: str = "unit",
) -> tuple[float | None, str | None, float | None, str | None]:
    """Compute normalized unit price (NIS per 100g, per 100ml, or per 1 unit).

    Returns: (unit_price_nis, unit_price_base, pack_size_base, formatted_label).
    """
    if price_nis <= 0:
        return None, None, None, None

    # 1. Fresh weighted produce is priced per 1 kg (1000g)
    if selling_method == "weight":
        up = round(price_nis / 10.0, 2)
        return up, "100g", 1000.0, f"{up:.2f} ₪ / 100 גרם"

    base_size: float | None = None
    base_unit: str | None = None

    # 2. Structured weight_value + weight_uom from store API
    if weight_value is not None and weight_uom:
        try:
            wv = float(str(weight_value).strip().replace(",", "."))
            base_size, base_unit = _uom_to_base(wv, str(weight_uom))
            # Check if product name specifies an explicit consumer multipack (e.g. "5*25גר" when API reports per-bar 25g).
            # Guard against wholesaler shipping-case notation in catalog titles (e.g. Rami Levy "פיטנס 16*140גרם" priced at 8.40 NIS
            # for a SINGLE 140g box): require mult <= 12 AND per-subpack price >= 1.50 NIS.
            if base_size is not None and name:
                m_multi = _PACK_SIZE_RE.search(name)
                if m_multi and m_multi.group(1):
                    mult = float(m_multi.group(1))
                    unit_val = float(m_multi.group(2))
                    m_base, m_unit = _uom_to_base(unit_val, m_multi.group(3))
                    if (
                        1 < mult <= 12
                        and (price_nis / mult) >= 1.50
                        and m_unit == base_unit
                        and m_base is not None
                        and abs(m_base - base_size) < 1e-6
                    ):
                        base_size = base_size * mult
        except (TypeError, ValueError):
            pass

    # 3. Parse weight_text (e.g. Shufersal unitDescription / Wolt unit_info / Victory weightText) or product name
    if base_size is None:
        for candidate_text in (weight_text or "", name or ""):
            if not candidate_text:
                continue
            m = _PACK_SIZE_RE.search(candidate_text)
            if m:
                mult = float(m.group(1)) if m.group(1) else 1.0
                val = float(m.group(2)) * mult
                uom = m.group(3)
                base_size, base_unit = _uom_to_base(val, uom)
                if base_size is not None:
                    break

    if base_size is None or base_size <= 0 or base_unit is None:
        return None, None, None, None

    if base_unit == "100g":
        up = round(price_nis / (base_size / 100.0), 2)
        return up, "100g", round(base_size, 2), f"{up:.2f} ₪ / 100 גרם"
    if base_unit == "100ml":
        up = round(price_nis / (base_size / 100.0), 2)
        return up, "100ml", round(base_size, 2), f"{up:.2f} ₪ / 100 מ\"ל"
    up = round(price_nis / base_size, 2)
    return up, "unit", round(base_size, 2), f"{up:.2f} ₪ / יח'"


def sort_product_matches(matches: list[ProductMatch]) -> list[ProductMatch]:
    """Rank candidate products: exact/full-attribute matches first, PURE CHEAPEST per gram/ml/unit wins.

    - Tier 0 (score >= 99): exact barcode or exact produce name -> cheapest unit price (or pack price) first
    - Tier 1 (score >= 70): satisfies all title attributes & brand -> cheapest unit price (or pack price) first
    - Tier 2 (score < 70): partial/mismatch -> highest relevance score first
    """
    # Determine dominant unit_price_base among valid Tier 0/1 candidates so we only compare compatible units
    valid_bases = [m.unit_price_base for m in matches if m.available and m.match_score >= 70.0 and m.unit_price_base]
    dominant_base: str | None = None
    if valid_bases:
        dominant_base = max(set(valid_bases), key=valid_bases.count)

    def _effective_price(m: ProductMatch) -> tuple[int, float, float]:
        if dominant_base and m.unit_price_base == dominant_base and m.unit_price_nis is not None:
            return (0, m.unit_price_nis, m.price_nis)
        # Fallback when this candidate lacks unit price in the dominant unit family
        return (1 if dominant_base else 0, m.price_nis, m.price_nis)

    def _key(m: ProductMatch) -> tuple[int, int, int, float, float, float]:
        unavail = 0 if m.available else 1
        if m.match_score >= 99.0:
            missing_u, p1, p2 = _effective_price(m)
            return (unavail, 0, missing_u, p1, p2, -m.match_score)
        if m.match_score >= 70.0:
            missing_u, p1, p2 = _effective_price(m)
            return (unavail, 1, missing_u, p1, p2, -m.match_score)
        return (unavail, 2, 0, -m.match_score, m.price_nis, 0.0)

    return sorted(matches, key=_key)


class GroceryProvider(ABC):
    """Base contract for any supermarket or produce chain adapter."""

    chain_id: ChainId
    display_name: str
    category: ChainCategory = ChainCategory.SUPERMARKET
    capabilities: ChainCapabilities

    @abstractmethod
    async def status(self) -> ChainStatus:
        """Check auth readiness, store/branch context, and capabilities."""

    @abstractmethod
    async def search_products(
        self,
        query: str,
        *,
        barcode: str | None = None,
        preferred_brand: str | None = None,
        limit: int = 5,
    ) -> list[ProductMatch]:
        """Search live chain catalog by barcode (preferred) or query text."""

    async def get_cart(self) -> dict[str, Any]:
        """Fetch current live cart contents if supported and authenticated."""
        return {
            "chain": self.chain_id.value,
            "supported": False,
            "authenticated": False,
            "items": [],
            "message": f"Live cart read not available for {self.display_name}.",
        }

    @abstractmethod
    async def fill_cart(
        self,
        items: list[CartItemRequest],
        *,
        mode: str = "replace",
    ) -> CartFillResult:
        """Fill the online cart via API (if authenticated) or return a zero-search browser manifest."""

    async def clear_cart(self) -> dict[str, Any]:
        """Clear the live cart if supported and authenticated."""
        return {
            "chain": self.chain_id.value,
            "ok": False,
            "message": f"Direct cart clear not supported for {self.display_name}.",
        }

    async def auth_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        """Store, validate, or clear chain session credentials."""
        return {
            "chain": self.chain_id.value,
            "ok": False,
            "message": f"Unsupported auth action '{action}' for {self.chain_id.value}.",
        }
