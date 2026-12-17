"""Canonical Israeli Grocery Catalog backed by official Price Transparency Law daily feeds + SQLite FTS5.

Aggregates daily official `PriceFull` XML feeds across 8 major Israeli supermarket chains
(Shufersal, Rami Levy, Tiv Taam, Carrefour, Yochananof, Freshmarket, Osher Ad, AM:PM/Dor Alon)
plus a curated Fresh Produce catalog into a local SQLite FTS5 index (~30k-45k real Israeli SKUs).

Provides:
- Sub-10ms as-you-type autocomplete ranked by cross-chain availability (`chain_count`) & relevance
- Exact 13-digit GS1/EAN barcodes, clean Hebrew titles, normalized brands, pack sizes, and thumbnails
- Brand-stripped `generic_name` for accurate "allow cheaper brands" comparison
- Bilingual Hebrew/English query support & bulk shopping-list auto-matching
"""

from __future__ import annotations

import asyncio
import gzip
import json
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any

import httpx
from rapidfuzz import fuzz

from .adapters.base import (
    DEFAULT_UA,
    _GENERIC_TOKENS,
    _KNOWN_BRANDS,
    _NON_IDENTITY_MODIFIERS,
    ean13_checksum_valid,
    is_store_private_label_barcode,
    normalize_search_query,
    produce_singular_query,
)
from .parser import parse_grocery_line
from .security import sanitize_text

# Preferred display-name quality order when merging identical barcodes across chains
# (Rami Levy / Tiv Taam / Carrefour / Yochananof have full descriptive names; Shufersal PriceFull truncates at ~25 chars)
CHAIN_NAME_PRIORITY: dict[str, int] = {
    "rami_levy": 1,
    "tiv_taam": 2,
    "carrefour": 3,
    "yochananof": 4,
    "freshmarket": 5,
    "ampm": 6,
    "shufersal": 7,
    "osher_ad": 8,
}

CHAIN_DISPLAY_LABELS: dict[str, str] = {
    "shufersal": "שופרסל",
    "rami_levy": "רמי לוי",
    "tiv_taam": "טיב טעם",
    "carrefour": "קרפור",
    "yochananof": "יוחננוף",
    "freshmarket": "פרשמרקט",
    "ampm": "am:pm",
    "osher_ad": "אושר עד",
}

STORE_PRIVATE_LABEL_BRAND_WORDS: tuple[str, ...] = (
    "שופרסל",
    "רמי לוי",
    "קרפור",
    "טיב טעם",
    "ויקטורי",
    "יוחננוף",
    "פרשמרקט",
    "אושר עד",
    "מותג פרטי",
    "shufersal",
    "carrefour",
)

# Common English -> Hebrew grocery search aliases (supplements produce aliases)
EN_TO_HE_ALIASES: dict[str, str] = {
    "milk": "חלב",
    "soy milk": "משקה סויה",
    "oat milk": "משקה שיבולת שועל",
    "almond milk": "משקה שקדים",
    "cottage": "קוטג",
    "cottage cheese": "קוטג",
    "cheese": "גבינה",
    "yellow cheese": "גבינה צהובה",
    "cream cheese": "גבינת שמנת",
    "butter": "חמאה",
    "yogurt": "יוגורט",
    "cream": "שמנת",
    "sour cream": "שמנת חמוצה",
    "eggs": "ביצים",
    "egg": "ביצים",
    "bread": "לחם",
    "pita": "פיתה",
    "challah": "חלה",
    "buns": "לחמניות",
    "flour": "קמח",
    "sugar": "סוכר",
    "salt": "מלח",
    "rice": "אורז",
    "pasta": "פסטה",
    "spaghetti": "ספגטי",
    "oil": "שמן",
    "olive oil": "שמן זית",
    "canola oil": "שמן קנולה",
    "tuna": "טונה",
    "hummus": "חומוס",
    "tahini": "טחינה",
    "tehina": "טחינה",
    "ketchup": "קטשופ",
    "mayo": "מיונז",
    "mayonnaise": "מיונז",
    "mustard": "חרדל",
    "honey": "דבש",
    "jam": "ריבה",
    "peanut butter": "חמאת בוטנים",
    "nutella": "נוטלה",
    "coffee": "קפה",
    "instant coffee": "קפה נמס",
    "tea": "תה",
    "cocoa": "קקאו",
    "chocolate": "שוקולד",
    "bamba": "במבה",
    "bissli": "ביסלי",
    "chips": "תפוציפס",
    "cereal": "דגני בוקר",
    "cornflakes": "קורנפלקס",
    "oats": "שיבולת שועל",
    "water": "מים מינרליים",
    "cola": "קולה",
    "coke": "קוקה קולה",
    "soda": "סודה",
    "juice": "מיץ",
    "beer": "בירה",
    "wine": "יין",
    "chicken": "עוף",
    "chicken breast": "חזה עוף",
    "beef": "בקר",
    "salmon": "סלמון",
    "tofu": "טופו",
    "ice cream": "גלידה",
    "pizza": "פיצה",
    "toilet paper": "נייר טואלט",
    "paper towel": "מגבות נייר",
    "tissues": "טישו",
    "diapers": "חיתולים",
    "wipes": "מגבונים",
    "shampoo": "שמפו",
    "soap": "סבון",
    "toothpaste": "משחת שיניים",
    "detergent": "ג ל כביסה",
    "dish soap": "נוזל כלים",
    "trash bags": "שקיות אשפה",
    "aluminum foil": "רדיד אלומיניום",
    "baking paper": "נייר אפיה",
}

# Curated canonical Fresh Produce items (weighted/unit fruits, vegetables, herbs & mushrooms).
# Format: (slug, display_name, query, unit, unit_label, aliases)
CURATED_PRODUCE_ITEMS: list[tuple[str, str, str, str, str, str]] = [
    # Vegetables
    ("tomato", "עגבניות", "עגבניות", "kg", "ק\"ג", "עגבניה עגבנייה עגבניות tomato tomatoes"),
    ("cherry-tomato", "עגבניות שרי", "עגבניות שרי", "unit", "סלסלה", "שרי עגבניות שרי תמר cherry tomato tomatoes"),
    ("cucumber", "מלפפונים", "מלפפונים", "kg", "ק\"ג", "מלפפון מלפפונים cucumber cucumbers"),
    ("onion-dry", "בצל יבש", "בצל יבש", "kg", "ק\"ג", "בצל בצלים בצל יבש onion onions"),
    ("onion-red", "בצל סגול", "בצל סגול", "kg", "ק\"ג", "בצל סגול אדום red onion"),
    ("green-onion", "בצל ירוק", "בצל ירוק", "unit", "צרור", "בצל ירוק green onion scallion"),
    ("garlic", "שום טרי", "שום", "unit", "מארז", "שום שום טרי garlic"),
    ("carrot", "גזר", "גזר", "kg", "ק\"ג", "גזר גזרים carrot carrots"),
    ("red-pepper", "פלפל אדום (גמבה)", "פלפל אדום", "kg", "ק\"ג", "גמבה גמבות פלפל אדום פלפלים red pepper bell pepper"),
    ("yellow-pepper", "פלפל צהוב", "פלפל צהוב", "kg", "ק\"ג", "פלפל צהוב גמבה צהובה yellow pepper"),
    ("green-pepper", "פלפל ירוק", "פלפל ירוק", "kg", "ק\"ג", "פלפל ירוק green pepper"),
    ("orange-pepper", "פלפל כתום", "פלפל כתום", "kg", "ק\"ג", "פלפל כתום orange pepper"),
    ("chili-pepper", "פלפל חריף", "פלפל חריף", "kg", "ק\"ג", "פלפל חריף ירוק אדום chili hot pepper"),
    ("potato", "תפוחי אדמה", "תפוחי אדמה", "kg", "ק\"ג", "תפוח אדמה תפוחי אדמה תפוא potato potatoes"),
    ("sweet-potato", "בטטה", "בטטה", "kg", "ק\"ג", "בטטה בטטות sweet potato"),
    ("zucchini", "קישואים", "קישואים", "kg", "ק\"ג", "קישוא קישואים zucchini"),
    ("dark-zucchini", "זוקיני", "זוקיני", "kg", "ק\"ג", "זוקיני קישוא ירוק כהה zucchini"),
    ("broccoli", "ברוקולי טרי", "ברוקולי", "unit", "יח'", "ברוקולי broccoli"),
    ("cauliflower", "כרובית", "כרובית", "unit", "יח'", "כרובית cauliflower"),
    ("romaine-lettuce", "חסה ערבית", "חסה ערבית", "unit", "יח'", "חסה חסה ערבית lettuce romaine"),
    ("iceberg-lettuce", "חסה אייסברג", "חסה אייסברג", "unit", "יח'", "חסה אייסברג חסה עגולה iceberg lettuce"),
    ("white-cabbage", "כרוב לבן", "כרוב לבן", "unit", "יח'", "כרוב כרוב לבן cabbage"),
    ("red-cabbage", "כרוב סגול", "כרוב סגול", "unit", "יח'", "כרוב סגול כרוב אדום red cabbage"),
    ("eggplant", "חציל", "חציל", "kg", "ק\"ג", "חציל חצילים eggplant aubergine"),
    ("champignon", "פטריות שמפיניון", "פטריות שמפיניון", "unit", "סלסלה", "פטריות שמפיניון mushrooms champignon"),
    ("portobello", "פטריות פורטובלו", "פטריות פורטובלו", "unit", "סלסלה", "פטריות פורטובלו portobello mushrooms"),
    ("avocado", "אבוקדו", "אבוקדו", "kg", "ק\"ג", "אבוקדו avocado avocados"),
    ("celery", "סלרי", "סלרי", "unit", "צרור", "סלרי ראש סלרי celery"),
    ("radish", "צנונית", "צנונית", "unit", "מארז", "צנונית צנוניות צנון radish"),
    ("beet", "סלק טרי", "סלק", "kg", "ק\"ג", "סלק סלק אדום beet beetroot"),
    ("kohlrabi", "קולורבי", "קולורבי", "kg", "ק\"ג", "קולורבי קולרבי kohlrabi"),
    ("pumpkin", "דלעת", "דלעת", "kg", "ק\"ג", "דלעת pumpkin"),
    ("butternut-squash", "דלורית", "דלורית", "kg", "ק\"ג", "דלורית butternut squash"),
    ("spinach", "תרד טרי", "תרד", "unit", "שקית", "תרד תרד טרי עלי תרד spinach"),
    ("chard", "מנגולד", "מנגולד", "unit", "צרור", "מנגולד עלי מנגולד swiss chard"),
    ("arugula", "רוקט / ארוגולה", "רוקט", "unit", "מארז", "רוקט ארוגולה עלי רוקט arugula rocket"),
    ("baby-leaves", "עלי בייבי", "עלי בייבי", "unit", "מארז", "עלי בייבי בייבי לסלט baby leaves greens"),
    ("kale", "קייל", "קייל", "unit", "שקית", "קייל kale"),
    ("fennel", "שומר", "שומר", "kg", "ק\"ג", "שומר fennel"),
    ("asparagus", "אספרגוס", "אספרגוס", "unit", "צרור", "אספרגוס asparagus"),
    ("leek", "כרישה", "כרישה", "unit", "יח'", "כרישה פרסה leek"),
    ("green-beans", "שעועית ירוקה טרייה", "שעועית ירוקה", "unit", "מארז", "שעועית ירוקה טרייה green beans"),
    ("fresh-corn", "קלחי תירס טרי", "תירס טרי", "unit", "מארז", "תירס טרי קלחי תירס fresh corn"),
    # Fresh herbs
    ("cilantro", "כוסברה", "כוסברה", "unit", "צרור", "כוסברה cilantro coriander"),
    ("parsley", "פטרוזיליה", "פטרוזיליה", "unit", "צרור", "פטרוזיליה parsley"),
    ("dill", "שמיר", "שמיר", "unit", "צרור", "שמיר dill"),
    ("mint", "נענע", "נענע", "unit", "צרור", "נענע mint"),
    ("basil", "בזיליקום", "בזיליקום", "unit", "מארז", "בזיליקום ריחן basil"),
    ("chives", "עירית", "עירית", "unit", "מארז", "עירית chives"),
    ("rosemary", "רוזמרין", "רוזמרין", "unit", "מארז", "רוזמרין rosemary"),
    ("thyme", "טימין", "טימין", "unit", "מארז", "טימין thyme"),
    ("ginger", "ג'ינג'ר טרי", "ג'ינג'ר", "kg", "ק\"ג", "גינגר ג ינג ר זנגביל ginger"),
    # Fruits
    ("banana", "בננות", "בננות", "kg", "ק\"ג", "בננה בננות banana bananas"),
    ("apple", "תפוחי עץ", "תפוח עץ", "kg", "ק\"ג", "תפוח תפוחים תפוח עץ תפוחי עץ פינק ליידי חרמון גראני סמית apple apples"),
    ("pear", "אגסים", "אגסים", "kg", "ק\"ג", "אגס אגסים pear pears"),
    ("green-grapes", "ענבים ירוקים", "ענבים ירוקים", "kg", "ק\"ג", "ענבים ענבים ירוקים grapes green grapes"),
    ("red-grapes", "ענבים אדומים", "ענבים אדומים", "kg", "ק\"ג", "ענבים אדומים סגולים red grapes"),
    ("lemon", "לימון", "לימון", "kg", "ק\"ג", "לימון לימונים lemon lemons"),
    ("lime", "ליים", "ליים", "kg", "ק\"ג", "ליים lime"),
    ("orange", "תפוזים", "תפוזים", "kg", "ק\"ג", "תפוז תפוזים orange oranges"),
    ("clementine", "קלמנטינות", "קלמנטינות", "kg", "ק\"ג", "קלמנטינה קלמנטינות מנדרינה מנדרינות clementine mandarin"),
    ("grapefruit", "אשכולית", "אשכולית", "kg", "ק\"ג", "אשכולית אשכוליות אדומה צהובה grapefruit"),
    ("pomelo", "פומלה", "פומלה", "kg", "ק\"ג", "פומלה פומלית pomelo"),
    ("strawberry", "תות שדה", "תות שדה", "unit", "סלסלה", "תות תותים תות שדה strawberry strawberries"),
    ("blueberry", "אוכמניות טריות", "אוכמניות", "unit", "סלסלה", "אוכמניות אוכמניות טריות blueberry blueberries"),
    ("raspberry", "פטל טרי", "פטל", "unit", "סלסלה", "פטל raspberry raspberries"),
    ("cherry", "דובדבנים", "דובדבנים", "kg", "ק\"ג", "דובדבן דובדבנים cherry cherries"),
    ("mango", "מנגו", "מנגו", "kg", "ק\"ג", "מנגו mango"),
    ("watermelon", "אבטיח", "אבטיח", "unit", "יח'", "אבטיח watermelon"),
    ("melon", "מלון", "מלון", "unit", "יח'", "מלון melon cantaloupe"),
    ("peach", "אפרסקים", "אפרסקים", "kg", "ק\"ג", "אפרסק אפרסקים peach peaches"),
    ("nectarine", "נקטרינות", "נקטרינות", "kg", "ק\"ג", "נקטרינה נקטרינות nectarine nectarines"),
    ("plum", "שזיפים", "שזיפים", "kg", "ק\"ג", "שזיף שזיפים plum plums"),
    ("apricot", "משמש", "משמש", "kg", "ק\"ג", "משמש משמשים apricot apricots"),
    ("kiwi", "קיווי", "קיווי", "kg", "ק\"ג", "קיווי kiwi"),
    ("pineapple", "אננס", "אננס", "unit", "יח'", "אננס pineapple"),
    ("pomegranate", "רימון", "רימון", "kg", "ק\"ג", "רימון רימונים pomegranate"),
    ("fig", "תאנים", "תאנים", "unit", "סלסלה", "תאנה תאנים fig figs"),
    ("persimmon", "אפרסמון", "אפרסמון", "kg", "ק\"ג", "אפרסמון אפרסמונים persimmon"),
    ("passionfruit", "פסיפלורה", "פסיפלורה", "unit", "מארז", "פסיפלורה passionfruit"),
    ("fresh-dates", "תמרים לחים", "תמרים לחים", "unit", "מארז", "תמרים לחים צהובים fresh dates"),
]

# Noisy prefix/suffix patterns in raw Israeli PriceFull XML titles
_LEADING_NOISE_RE = re.compile(r"^[\s*•\-–—_.,!|]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_MFR_SUFFIX_RE = re.compile(
    r'\b(?:בע"מ|בע״מ|בעמ|מזון|השקעות|תעשיות|שיווק|יבוא|ושיווק|ליימן שליסל|י\.ד\.|מ\.י\.|ltd\.?|inc\.?)\b',
    re.IGNORECASE,
)
_KOSHER_NOISE_TOKENS = {
    "בדץ", "בד\"צ", "בד״צ", "מהדרין", "למהדרין", "עדח", "עד\"ח", "עד״ח",
    "כשר", "כשרות", "רבנות", "רובין", "לנדא", "חתם", "סופר", "חלק", "פרווה",
    "בעלז", "בעלזא", "מחפוד", "מוצר", "בפיקוח",
}
# Iconic product names that ARE the product identity (never strip from generic_name!)
_ICONIC_PRODUCT_NAMES = {
    "במבה", "ביסלי", "דוריטוס", "תפוציפס", "אפרופו", "צ'יטוס", "ציטוס",
    "קוקה קולה", "קולה", "פפסי", "ספרייט", "פאנטה", "שוופס", "פיוז טי",
    "מילקי", "אקטימל", "דניאלה", "גמדים", "מולר", "דנונה", "יולו",
    "שוקולית", "נסקפה", "נוטלה", "אוראו", "קינדר", "פסק זמן", "מקופלת",
    "טורטית", "בפלה", "בייגלה", "לוטוס",
}
_FLAVOR_VARIANT_TOKENS = {
    "זירו", "דיאט", "מקס", "נוגט", "חלבה", "תות", "וניל", "שוקולד", "גריל", "ברביקיו", "בצל", "פיצה",
    "בפלסטיק", "בקרטון", "בקבוק", "בפחית", "פחית", "כד", "שקית", "מארז", "רביעיה", "שישיה",
}
_NUM_PACK_TOKEN_RE = re.compile(r"^(?:\d+(?:[.*xX×\-/]\d+)*)(?:%|ג|גר|גרם|קג|ל|מל|ליטר|יח|מ)?$")
_GENERIC_FILLER_TOKENS = {
    "שומן", "בקרטון", "בבקבוק", "בקבוק", "גביע", "אריזה", "אריזת", "בשקית", "בפחית", "בצנצנת",
}
_FTS_CLEAN_RE = re.compile(r"[^\w\u0590-\u05ff%.\s]+")
_FINAL_HEB_TRANS = str.maketrans("םןץףך", "מנצפכ")
_SIZE_IN_NAME_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:גרם|גר'?|ג'?|ק\"ג|ק״ג|קג|קילו|ליטר|ל'?|מ\"ל|מ״ל|מל|יח'?|יחידות|גלילים|g|kg|ml|l)\b",
    re.IGNORECASE,
)


def _normalize_search_text(text: str) -> str:
    """Produce FTS-friendly normalized text preserving Hebrew, English, numbers, and percentages."""
    s = (text or "").replace('"', "").replace("״", "").replace("'", "").replace("׳", "")
    s = _FTS_CLEAN_RE.sub(" ", s.lower())
    return _MULTI_SPACE_RE.sub(" ", s).strip()


def _clean_item_name(raw: str) -> str:
    s = sanitize_text(raw, 140)
    s = _LEADING_NOISE_RE.sub("", s)
    # Remove trailing "| מוצר בפיקוח" boilerplate
    s = re.sub(r"\s*\|\s*מוצר בפיקוח.*$", "", s)
    s = _MULTI_SPACE_RE.sub(" ", s).strip()
    return s


def _normalize_barcode(raw_code: str, *, chain: str, is_weighted: bool) -> str | None:
    """Normalize an XML ItemCode to a canonical GS1/EAN barcode, or None for internal PLUs."""
    digits = re.sub(r"\D+", "", (raw_code or "").strip())
    if not digits:
        return None
    if len(digits) >= 8:
        # Strip excessive leading zeros on 14-digit GTINs if standard 13-digit EAN
        if len(digits) == 14 and digits.startswith("0"):
            digits = digits[1:]
        if 8 <= len(digits) <= 14:
            return digits
        return None
    # Shufersal & some chains store old Israeli 729000... EANs with leading 729000 stripped
    if not is_weighted and 5 <= len(digits) <= 7:
        cand = "729" + digits.zfill(10)
        if ean13_checksum_valid(cand):
            return cand
    return None


def _normalize_unit_label(qty: float | None, unit_qty: str, uom: str) -> tuple[float | None, str | None, str | None]:
    """Return (size_qty, size_unit, size_label) from PriceFull Quantity + UnitQty / UnitOfMeasure."""
    raw_u = (unit_qty or uom or "").strip()
    u_clean = re.sub(r'["״\'׳.\s]+', "", raw_u.lower())
    if qty is None or qty <= 0:
        return None, None, None
    # Ignore placeholder "1 unit" on multi-pack or unmeasured items unless meaningful
    unit_map: dict[str, str] = {
        "גרם": "גרם", "גרמים": "גרם", "גר": "גרם", "ג": "גרם", "g": "גרם", "gr": "גרם", "gram": "גרם", "grams": "גרם",
        "קג": "ק\"ג", "קילו": "ק\"ג", "קילוגרם": "ק\"ג", "קילוגרמים": "ק\"ג", "kg": "ק\"ג",
        "מל": "מ\"ל", "מיליליטר": "מ\"ל", "מיליליטרים": "מ\"ל", "ml": "מ\"ל",
        "ליטר": "ליטר", "ליטרים": "ליטר", "ל": "ליטר", "l": "ליטר", "lt": "ליטר", "liter": "ליטר",
        "יח": "יח'", "יחידה": "יח'", "יחידות": "יח'", "unit": "יח'", "units": "יח'",
        "גליל": "גלילים", "גלילים": "גלילים",
        "מטר": "מטר", "מטרים": "מטר",
    }
    norm_u = unit_map.get(u_clean)
    if not norm_u:
        return None, None, None
    # Convert 1000 גרם -> 1 ק"ג, 1000 מ"ל -> 1 ליטר for cleaner labels
    q_val = float(qty)
    if norm_u == "גרם" and q_val >= 1000 and q_val % 500 == 0:
        q_val = q_val / 1000.0
        norm_u = "ק\"ג"
    elif norm_u == "מ\"ל" and q_val >= 1000 and q_val % 250 == 0:
        q_val = q_val / 1000.0
        norm_u = "ליטר"
    if norm_u == "יח'" and q_val == 1.0:
        return 1.0, norm_u, None
    q_str = f"{q_val:g}"
    return q_val, norm_u, f"{q_str} {norm_u}"


def _clean_brand(name: str, raw_mfr: str | None) -> str | None:
    """Infer clean Israeli grocery brand from product title + ManufacturerName."""
    # 1. Check known consumer brands in product title first (much cleaner than raw ManufacturerName)
    name_norm = normalize_search_query(name).lower()
    name_padded = f" {name_norm} "
    name_tokens = set(name_norm.split())
    for kb in _KNOWN_BRANDS:
        kb_norm = normalize_search_query(kb).lower()
        if not kb_norm:
            continue
        if " " in kb_norm:
            if f" {kb_norm} " in name_padded:
                return kb
        elif kb_norm in name_tokens:
            return kb

    # 2. Check known consumer brands inside ManufacturerName
    mfr = sanitize_text(raw_mfr or "", 60).strip()
    if mfr and mfr.lower() not in ("לא ידוע", "unknown", "כללי", "אחר", "none", "null", "0", "-"):
        mfr_norm = normalize_search_query(mfr).lower()
        mfr_padded = f" {mfr_norm} "
        mfr_tokens = set(mfr_norm.split())
        for kb in _KNOWN_BRANDS:
            kb_norm = normalize_search_query(kb).lower()
            if not kb_norm:
                continue
            if " " in kb_norm:
                if f" {kb_norm} " in mfr_padded:
                    return kb
            elif kb_norm in mfr_tokens:
                return kb
        cleaned = _MFR_SUFFIX_RE.sub("", mfr)
        cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip(" -–—,./")
        if len(cleaned) >= 2:
            return cleaned[:40]
    return None


def _is_private_label(barcode: str | None, brand: str | None, name: str) -> bool:
    if barcode and is_store_private_label_barcode(barcode):
        return True
    hay = f"{brand or ''} {name}".lower()
    return any(w in hay for w in STORE_PRIVATE_LABEL_BRAND_WORDS)


def build_generic_query(name: str, brand: str | None, size_label: str | None = None) -> str:
    """Build a brand-stripped canonical product query for 'allow cheaper brands' comparison.

    Example:
        "קוטג' תנובה 5% שומן 250 ג' בד\"צ" (brand="תנובה") -> "קוטג' 5% 250 גרם"
        "חלב תנובה 3% בקרטון 1 ליטר" (brand="תנובה") -> "חלב 3% 1 ליטר"
        "קוקה קולה 1.5 ליטר" (brand="קוקה קולה") -> "קוקה קולה 1.5 ליטר" (kept because no generic noun left)
    """
    cleaned = _clean_item_name(name)
    if not cleaned:
        return ""

    # Tokenize preserving quotes inside words like קוטג' and % signs
    raw_tokens = cleaned.split()
    brand_tokens: set[str] = set()
    if brand:
        for bt in normalize_search_query(brand).lower().split():
            if bt:
                brand_tokens.add(bt)
    # Also strip store private-label names from generic query so a Shufersal/Rami Levy item can compare everywhere
    store_words = {"שופרסל", "רמי", "לוי", "קרפור", "ויקטורי", "יוחננוף"}

    kept: list[str] = []
    i = 0
    while i < len(raw_tokens):
        tok = raw_tokens[i]
        tok_norm = normalize_search_query(tok).lower()
        # Skip kosher / marketing / packaging filler noise
        if (
            tok_norm in _KOSHER_NOISE_TOKENS
            or tok in _KOSHER_NOISE_TOKENS
            or tok_norm in _GENERIC_FILLER_TOKENS
        ):
            i += 1
            continue
        # Skip brand tokens
        if tok_norm and tok_norm in brand_tokens:
            i += 1
            continue
        # Skip "רמי לוי" / "שופרסל" / "קרפור"
        if tok_norm in ("שופרסל", "קרפור", "ויקטורי", "יוחננוף"):
            i += 1
            continue
        if tok_norm == "רמי" and i + 1 < len(raw_tokens) and normalize_search_query(raw_tokens[i + 1]).lower() == "לוי":
            i += 2
            continue
        kept.append(tok)
        i += 1

    # Check if at least one meaningful non-size, non-modifier product noun remains!
    brand_is_iconic = bool(brand and normalize_search_query(brand).lower() in _ICONIC_PRODUCT_NAMES)
    meaningful_left = [
        t
        for t in (normalize_search_query(" ".join(kept)).lower().split())
        if t not in _GENERIC_TOKENS
        and t not in _NON_IDENTITY_MODIFIERS
        and t not in _FLAVOR_VARIANT_TOKENS
        and t not in store_words
        and not _NUM_PACK_TOKEN_RE.fullmatch(t)
        and not any(ch.isdigit() for ch in t)
        and len(t) >= 2
    ]
    if brand_is_iconic or not meaningful_left:
        # Product IS its brand identity (e.g. "קוקה קולה 1.5 ליטר", "במבה 80 גרם", "נוטלה 350 גרם")
        # Strip only kosher noise from original name
        safe_kept = [
            t for t in raw_tokens
            if normalize_search_query(t).lower() not in _KOSHER_NOISE_TOKENS and t not in _KOSHER_NOISE_TOKENS
        ]
        result = " ".join(safe_kept).strip() or cleaned
    else:
        result = " ".join(kept).strip()

    # Append or complete size_label if no explicit unit is mentioned in the generic query
    if size_label and not _SIZE_IN_NAME_RE.search(result):
        qty_m = re.match(r"(\d+(?:\.\d+)?)", size_label)
        qty_tok = qty_m.group(1) if qty_m else ""
        if qty_tok and re.search(rf"(?:^|\s){re.escape(qty_tok)}$", result):
            # Replace truncated trailing number (e.g. "חלב 3% 1" -> "חלב 3% 1 ליטר")
            result = re.sub(rf"(?:^|\s){re.escape(qty_tok)}$", f" {size_label}", result).strip()
        elif not (qty_tok and re.search(rf"(?<!\d){re.escape(qty_tok)}(?!\d)", result)):
            result = f"{result} {size_label}"
    return _MULTI_SPACE_RE.sub(" ", result).strip()


# ---------------------------------------------------------------------------
# Official Price Transparency Law Feed Downloaders
# ---------------------------------------------------------------------------

def _parse_pricefull_xml(raw_bytes: bytes, chain: str) -> list[dict[str, Any]]:
    """Parse a PriceFull gzipped or plain XML payload into normalized product records."""
    if raw_bytes[:2] == b"\x1f\x8b":
        raw_bytes = gzip.decompress(raw_bytes)
    root = ET.fromstring(raw_bytes)
    out: list[dict[str, Any]] = []
    for elem in root.iter("Item"):
        code = (elem.findtext("ItemCode") or "").strip()
        name_raw = (elem.findtext("ItemName") or "").strip()
        if not code or not name_raw:
            continue
        is_weighted = (elem.findtext("bIsWeighted") or "0").strip() == "1"
        barcode = _normalize_barcode(code, chain=chain, is_weighted=is_weighted)
        if not barcode:
            continue
        # Skip non-grocery junk prices
        price_raw = (elem.findtext("ItemPrice") or "").strip()
        try:
            price = float(price_raw)
        except ValueError:
            price = 0.0
        if price <= 0 or price > 2500:
            continue

        qty_raw = (elem.findtext("Quantity") or "").strip()
        try:
            qty_val = float(qty_raw)
        except ValueError:
            qty_val = None

        mfr = (elem.findtext("ManufacturerName") or "").strip() or None
        unit_qty = (elem.findtext("UnitQty") or "").strip()
        uom = (elem.findtext("UnitOfMeasure") or "").strip()
        name = _clean_item_name(name_raw)
        if len(name) < 2:
            continue
        size_qty, size_unit, size_label = _normalize_unit_label(qty_val, unit_qty, uom)
        out.append(
            {
                "chain": chain,
                "barcode": barcode,
                "name": name,
                "mfr": mfr,
                "size_qty": size_qty,
                "size_unit": size_unit,
                "size_label": size_label,
                "is_weighted": is_weighted,
                "price_nis": round(price, 2),
            }
        )
    return out


async def _fetch_shufersal_feed(timeout: float = 35.0) -> tuple[str, list[dict[str, Any]], str | None]:
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, verify=False) as c:
            urls: list[str] = []
            for store_id in ("413", "0"):
                r = await c.get(
                    f"https://prices.shufersal.co.il/FileObject/UpdateCategory?catID=2&storeId={store_id}&sort=Time&sortdir=DESC",
                    headers={"User-Agent": DEFAULT_UA},
                )
                urls = re.findall(
                    r'https://pricesprodpublic\.blob\.core\.windows\.net/pricefull/PriceFull[^"\'<\s]+',
                    r.text,
                )
                if urls:
                    break
            if not urls:
                return "shufersal", [], "No PriceFull URL found"
            u = urls[0].replace("&amp;", "&")
            rf = await c.get(u, headers={"User-Agent": DEFAULT_UA})
            rf.raise_for_status()
            items = _parse_pricefull_xml(rf.content, "shufersal")
            return "shufersal", items, None
    except Exception as exc:
        return "shufersal", [], str(exc)[:180]


async def _fetch_carrefour_feed(timeout: float = 35.0) -> tuple[str, list[dict[str, Any]], str | None]:
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, verify=False) as c:
            r = await c.get("https://prices.carrefour.co.il/", headers={"User-Agent": DEFAULT_UA})
            r.raise_for_status()
            m_files = re.search(r"files\s*=\s*(\[.*?\]);", r.text, re.S)
            if not m_files:
                return "carrefour", [], "No files array in HTML"
            flist = json.loads(m_files.group(1))
            pf = [f for f in flist if str(f.get("name", "")).startswith("PriceFull")]
            if not pf:
                return "carrefour", [], "No PriceFull entries"
            pf.sort(key=lambda x: int(x.get("size") or 0), reverse=True)
            fname = str(pf[0]["name"])
            dm = re.search(r"-(\d{8})-", fname)
            dstr = dm.group(1) if dm else ""
            dl_url = f"https://prices.carrefour.co.il/{dstr}/{fname}" if dstr else f"https://prices.carrefour.co.il/{fname}"
            rf = await c.get(dl_url, headers={"User-Agent": DEFAULT_UA})
            rf.raise_for_status()
            items = _parse_pricefull_xml(rf.content, "carrefour")
            return "carrefour", items, None
    except Exception as exc:
        return "carrefour", [], str(exc)[:180]


async def _fetch_cerberus_feed(chain: str, username: str, timeout: float = 35.0) -> tuple[str, list[dict[str, Any]], str | None]:
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, verify=False) as c:
            r0 = await c.get("https://url.publishedprices.co.il/login", headers={"User-Agent": DEFAULT_UA})
            m_tok = re.search(r'name="csrftoken"\s+content="([^"]+)"', r0.text)
            if not m_tok:
                return chain, [], "Missing csrftoken"
            tok = m_tok.group(1)
            await c.post(
                "https://url.publishedprices.co.il/login/user",
                data={"username": username, "password": "", "Submit": "Sign in", "csrftoken": tok},
                headers={"User-Agent": DEFAULT_UA},
            )
            r_page = await c.get("https://url.publishedprices.co.il/file", headers={"User-Agent": DEFAULT_UA})
            m_tok2 = re.search(r'name="csrftoken"\s+content="([^"]+)"', r_page.text)
            tok2 = m_tok2.group(1) if m_tok2 else tok
            rd = await c.post(
                "https://url.publishedprices.co.il/file/json/dir",
                data={"sSearch": "PriceFull", "iDisplayLength": "25", "csrftoken": tok2},
                headers={"User-Agent": DEFAULT_UA},
            )
            rows = rd.json().get("aaData") or []
            if not rows:
                return chain, [], "Empty directory listing"
            # Pick largest PriceFull file (broadest hypermarket/online catalog)
            best = max(rows, key=lambda x: int(x.get("size") or 0))
            rf = await c.get(
                f"https://url.publishedprices.co.il/file/d/{best['name']}",
                headers={"User-Agent": DEFAULT_UA},
            )
            rf.raise_for_status()
            items = _parse_pricefull_xml(rf.content, chain)
            return chain, items, None
    except Exception as exc:
        return chain, [], str(exc)[:180]


# ---------------------------------------------------------------------------
# SQLite FTS5 Canonical Catalog Store
# ---------------------------------------------------------------------------

@dataclass
class CatalogProduct:
    id: str
    barcode: str | None
    name: str
    generic_name: str
    brand: str | None
    size_label: str | None
    unit: str
    is_weighted: bool
    is_produce: bool
    is_private_label: bool
    chain_count: int
    chains: list[str]
    min_price_nis: float | None
    max_price_nis: float | None
    median_price_nis: float | None
    image_url: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "barcode": self.barcode,
            "name": self.name,
            "generic_name": self.generic_name,
            "brand": self.brand,
            "size_label": self.size_label,
            "unit": self.unit,
            "is_weighted": self.is_weighted,
            "is_produce": self.is_produce,
            "is_private_label": self.is_private_label,
            "chain_count": self.chain_count,
            "chains": self.chains,
            "min_price_nis": self.min_price_nis,
            "max_price_nis": self.max_price_nis,
            "median_price_nis": self.median_price_nis,
            "image_url": self.image_url,
        }


class IsraeliCatalog:
    """Fast local SQLite FTS5 catalog of real Israeli supermarket products + fresh produce."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._refresh_lock = asyncio.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id TEXT PRIMARY KEY,
                    barcode TEXT,
                    name TEXT NOT NULL,
                    generic_name TEXT NOT NULL,
                    brand TEXT,
                    size_qty REAL,
                    size_unit TEXT,
                    size_label TEXT,
                    unit TEXT NOT NULL DEFAULT 'unit',
                    is_weighted INTEGER NOT NULL DEFAULT 0,
                    is_produce INTEGER NOT NULL DEFAULT 0,
                    is_private_label INTEGER NOT NULL DEFAULT 0,
                    chain_count INTEGER NOT NULL DEFAULT 1,
                    chains_json TEXT NOT NULL DEFAULT '[]',
                    min_price_nis REAL,
                    max_price_nis REAL,
                    median_price_nis REAL,
                    image_url TEXT,
                    aliases TEXT NOT NULL DEFAULT '',
                    search_text TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_products_barcode ON products(barcode);
                CREATE INDEX IF NOT EXISTS idx_products_chain_count ON products(chain_count DESC);

                CREATE VIRTUAL TABLE IF NOT EXISTS products_fts USING fts5(
                    id UNINDEXED,
                    search_text,
                    brand,
                    aliases,
                    barcode,
                    tokenize='unicode61 remove_diacritics 2'
                );

                CREATE TABLE IF NOT EXISTS catalog_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def get_meta(self) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM catalog_meta").fetchall()
            meta = {r["key"]: r["value"] for r in rows}
            cnt = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
            prod_cnt = conn.execute("SELECT COUNT(*) FROM products WHERE is_produce = 1").fetchone()[0]
        built_at = float(meta.get("built_at") or 0)
        age_hours = round((time.time() - built_at) / 3600.0, 2) if built_at else None
        source_stats = {}
        if meta.get("source_stats_json"):
            try:
                source_stats = json.loads(meta["source_stats_json"])
            except Exception:
                pass
        return {
            "ready": cnt > 0,
            "total_products": cnt,
            "packaged_products": cnt - prod_cnt,
            "produce_products": prod_cnt,
            "built_at": built_at or None,
            "age_hours": age_hours,
            "chains_synced": int(meta.get("chains_synced") or 0),
            "source_stats": source_stats,
        }

    def is_stale(self, max_age_hours: float = 24.0) -> bool:
        m = self.get_meta()
        if not m["ready"] or m["packaged_products"] < 1000:
            return True
        return m["age_hours"] is None or m["age_hours"] > max_age_hours

    async def refresh(self) -> dict[str, Any]:
        """Download official PriceFull feeds from 8 major Israeli chains in parallel and rebuild FTS5 index."""
        async with self._refresh_lock:
            t0 = time.monotonic()
            tasks = [
                _fetch_shufersal_feed(),
                _fetch_carrefour_feed(),
                _fetch_cerberus_feed("rami_levy", "RamiLevi"),
                _fetch_cerberus_feed("tiv_taam", "TivTaam"),
                _fetch_cerberus_feed("yochananof", "yohananof"),
                _fetch_cerberus_feed("freshmarket", "FreshMarket"),
                _fetch_cerberus_feed("osher_ad", "osherad"),
                _fetch_cerberus_feed("ampm", "doralon"),
            ]
            feed_results = await asyncio.gather(*tasks)

            # Merge listings by canonical barcode
            by_barcode: dict[str, list[dict[str, Any]]] = {}
            source_stats: dict[str, Any] = {}
            chains_ok = 0
            for chain, items, err in feed_results:
                if items:
                    chains_ok += 1
                source_stats[chain] = {
                    "items": len(items),
                    "ok": len(items) > 0,
                    "error": err,
                }
                for it in items:
                    by_barcode.setdefault(it["barcode"], []).append(it)

            if chains_ok == 0:
                return {
                    "ok": False,
                    "error": "All official PriceFull feeds failed.",
                    "source_stats": source_stats,
                }

            # Build normalized product rows
            rows_to_insert: list[tuple[Any, ...]] = []
            fts_to_insert: list[tuple[Any, ...]] = []

            # 1. Curated Fresh Produce items first
            for slug, display_name, query_str, unit, unit_label, aliases in CURATED_PRODUCE_ITEMS:
                pid = f"produce:{slug}"
                search_txt = _normalize_search_text(f"{display_name} {query_str}")
                alias_norm = _normalize_search_text(aliases)
                rows_to_insert.append(
                    (
                        pid,
                        None,
                        display_name,
                        query_str,
                        None,
                        1.0,
                        unit_label,
                        f"1 {unit_label}",
                        unit,
                        1 if unit == "kg" else 0,
                        1,
                        0,
                        8,
                        json.dumps(list(CHAIN_DISPLAY_LABELS.keys())),
                        None,
                        None,
                        None,
                        None,
                        alias_norm,
                        search_txt,
                    )
                )
                fts_to_insert.append((pid, search_txt, "", alias_norm, ""))

            # 2. Packaged / barcoded supermarket products merged across chains
            for barcode, entries in by_barcode.items():
                # Sort entries by chain name quality
                entries.sort(key=lambda e: CHAIN_NAME_PRIORITY.get(e["chain"], 99))
                chains_seen: list[str] = []
                prices: list[float] = []
                best_name = entries[0]["name"]
                best_mfr: str | None = None
                best_size_qty: float | None = None
                best_size_unit: str | None = None
                best_size_label: str | None = None
                is_weighted = False

                for e in entries:
                    if e["chain"] not in chains_seen:
                        chains_seen.append(e["chain"])
                    prices.append(e["price_nis"])
                    if not best_mfr and e["mfr"]:
                        best_mfr = e["mfr"]
                    if not best_size_label and e["size_label"]:
                        best_size_qty = e["size_qty"]
                        best_size_unit = e["size_unit"]
                        best_size_label = e["size_label"]
                    if e["is_weighted"]:
                        is_weighted = True

                # Prefer the clearest, non-truncated descriptive Hebrew name across chains
                hebrew_entries = [
                    e for e in entries
                    if any("\u0590" <= ch <= "\u05ff" for ch in e["name"]) and len(e["name"]) >= 4
                ]
                if hebrew_entries:
                    def _name_quality(e: dict[str, Any]) -> tuple[int, int, int]:
                        n = e["name"]
                        # Penalize names truncated right at a bare digit or 1-letter cut ("חלב 3% 1", "גבינה 200 ג")
                        ends_truncated = 1 if re.search(r"(?:\s\d+(?:\.\d+)?|\s[א-ת])$", n) else 0
                        # Prefer complete descriptive length (22..55 chars) over 18-24 char POS truncations
                        good_len = min(len(n), 55)
                        prio = CHAIN_NAME_PRIORITY.get(e["chain"], 99)
                        return (-ends_truncated, good_len, -prio)

                    best_entry = max(hebrew_entries, key=_name_quality)
                    best_name = best_entry["name"]
                    # If even best_name ends with a dangling size number (e.g. "חלב תנובה 3% 1"), complete its unit
                    if best_size_label and not _SIZE_IN_NAME_RE.search(best_name):
                        qm = re.match(r"(\d+(?:\.\d+)?)", best_size_label)
                        if qm and re.search(rf"\s{re.escape(qm.group(1))}$", best_name):
                            best_name = re.sub(rf"\s{re.escape(qm.group(1))}$", f" {best_size_label}", best_name)

                # Infer brand across ALL chains' names + ManufacturerNames so a single missing chain doesn't drop brand
                brand: str | None = None
                for e in entries:
                    b_cand = _clean_brand(e["name"], e["mfr"])
                    if b_cand:
                        brand = b_cand
                        break
                generic_name = build_generic_query(best_name, brand, best_size_label)
                priv = 1 if _is_private_label(barcode, brand, best_name) else 0

                # Collect unique alternate chain titles into aliases so searching any chain's phrasing hits!
                alt_names: set[str] = set()
                for e in entries:
                    n_norm = _normalize_search_text(e["name"])
                    if n_norm:
                        alt_names.add(n_norm)
                if best_size_label:
                    alt_names.add(_normalize_search_text(best_size_label))
                # Include final-letter normalized Hebrew for typo-tolerant matching
                search_txt = _normalize_search_text(best_name)
                aliases_str = " ".join(sorted(alt_names))[:400]

                # Rami Levy CDN hosts reliable small thumbnails keyed by barcode for items they carry
                image_url = (
                    f"https://img.rami-levy.co.il/product/{barcode}/small.jpg"
                    if "rami_levy" in chains_seen
                    else None
                )

                min_p = round(min(prices), 2)
                max_p = round(max(prices), 2)
                med_p = round(float(median(prices)), 2)

                rows_to_insert.append(
                    (
                        barcode,
                        barcode,
                        best_name,
                        generic_name or best_name,
                        brand,
                        best_size_qty,
                        best_size_unit,
                        best_size_label,
                        "kg" if is_weighted else "unit",
                        1 if is_weighted else 0,
                        0,
                        priv,
                        len(chains_seen),
                        json.dumps(chains_seen),
                        min_p,
                        max_p,
                        med_p,
                        image_url,
                        aliases_str,
                        search_txt,
                    )
                )
                fts_to_insert.append(
                    (
                        barcode,
                        search_txt,
                        _normalize_search_text(brand or ""),
                        aliases_str,
                        barcode,
                    )
                )

            # Atomic rebuild in SQLite
            with self._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("DELETE FROM products")
                conn.execute("DELETE FROM products_fts")
                conn.executemany(
                    """
                    INSERT INTO products (
                        id, barcode, name, generic_name, brand,
                        size_qty, size_unit, size_label, unit,
                        is_weighted, is_produce, is_private_label,
                        chain_count, chains_json,
                        min_price_nis, max_price_nis, median_price_nis,
                        image_url, aliases, search_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows_to_insert,
                )
                conn.executemany(
                    "INSERT INTO products_fts (id, search_text, brand, aliases, barcode) VALUES (?, ?, ?, ?, ?)",
                    fts_to_insert,
                )
                now_ts = str(time.time())
                meta_pairs = [
                    ("built_at", now_ts),
                    ("chains_synced", str(chains_ok)),
                    ("source_stats_json", json.dumps(source_stats, ensure_ascii=False)),
                ]
                conn.executemany(
                    "INSERT OR REPLACE INTO catalog_meta (key, value) VALUES (?, ?)",
                    meta_pairs,
                )
                conn.commit()

            duration_s = round(time.monotonic() - t0, 2)
            return {
                "ok": True,
                "duration_seconds": duration_s,
                "total_products": len(rows_to_insert),
                "packaged_products": len(by_barcode),
                "produce_products": len(CURATED_PRODUCE_ITEMS),
                "chains_synced": chains_ok,
                "source_stats": source_stats,
            }

    def get_by_id(self, product_id: str) -> CatalogProduct | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM products WHERE id = ? OR barcode = ?", (product_id, product_id)).fetchone()
            return self._row_to_product(row) if row else None

    def _row_to_product(self, r: sqlite3.Row) -> CatalogProduct:
        try:
            chains = json.loads(r["chains_json"] or "[]")
        except Exception:
            chains = []
        return CatalogProduct(
            id=r["id"],
            barcode=r["barcode"],
            name=r["name"],
            generic_name=r["generic_name"],
            brand=r["brand"],
            size_label=r["size_label"],
            unit=r["unit"],
            is_weighted=bool(r["is_weighted"]),
            is_produce=bool(r["is_produce"]),
            is_private_label=bool(r["is_private_label"]),
            chain_count=int(r["chain_count"]),
            chains=chains,
            min_price_nis=r["min_price_nis"],
            max_price_nis=r["max_price_nis"],
            median_price_nis=r["median_price_nis"],
            image_url=r["image_url"],
        )

    def _expand_query(self, raw_q: str) -> tuple[str, str | None]:
        """Return (normalized_query, optional_hebrew_translation_for_english_input)."""
        q_norm = _normalize_search_text(raw_q)
        if not q_norm:
            return "", None
        # Exact English phrase translation
        if q_norm in EN_TO_HE_ALIASES:
            return q_norm, EN_TO_HE_ALIASES[q_norm]
        # Prefix match on English dictionary for as-you-type English (e.g. "cott" -> "קוטג", "avoc" -> "אבוקדו")
        if re.fullmatch(r"[a-z\s]+", q_norm) and len(q_norm) >= 3:
            for en_k, he_v in EN_TO_HE_ALIASES.items():
                if en_k.startswith(q_norm):
                    return q_norm, he_v
        return q_norm, None

    def _build_fts_expr(self, text: str) -> str:
        """Build a safe FTS5 MATCH expression with prefix wildcard and Hebrew plural/singular stems."""
        toks = [t for t in text.split() if t]
        if not toks:
            return ""
        parts: list[str] = []
        for t in toks[:8]:
            safe = t.replace('"', "").replace("*", "").replace("%", "")
            if not safe:
                continue
            variants = {safe}
            # Hebrew plural -> singular expansion for FTS recall (e.g. עגבניות -> עגבני, מלפפונים -> מלפפון)
            if len(safe) >= 5 and safe.endswith("יות"):
                variants.add(safe[:-3] + "יה")
                variants.add(safe[:-2])
            elif len(safe) >= 4 and safe.endswith("ות"):
                variants.add(safe[:-2] + "ה")
                variants.add(safe[:-2])
            elif len(safe) >= 4 and safe.endswith("ים"):
                variants.add(safe[:-2])
            # Also handle trailing % in token (e.g. "3%" -> match "3")
            if len(variants) == 1:
                parts.append(f'"{safe}"*')
            else:
                ors = " OR ".join(f'"{v}"*' for v in sorted(variants))
                parts.append(f"({ors})")
        return " AND ".join(parts)

    def search(
        self,
        query: str,
        *,
        limit: int = 15,
        include_produce: bool = True,
    ) -> list[dict[str, Any]]:
        """Instant (<10ms) typeahead search over the canonical Israeli catalog."""
        raw = (query or "").strip()
        if not raw:
            return []

        limit = max(1, min(limit, 50))
        q_norm, he_alias = self._expand_query(raw)
        if not q_norm:
            return []

        with self._connect() as conn:
            # 1. Exact / prefix barcode lookup when user types 5+ digits
            digits_only = re.sub(r"\D+", "", raw)
            if len(digits_only) >= 5 and digits_only == raw.replace("-", "").replace(" ", ""):
                rows = conn.execute(
                    """
                    SELECT * FROM products
                    WHERE barcode LIKE ?
                    ORDER BY (barcode = ?) DESC, chain_count DESC, length(name) ASC
                    LIMIT ?
                    """,
                    (f"{digits_only}%", digits_only, limit),
                ).fetchall()
                return [self._row_to_product(r).to_dict() for r in rows]

            # 2. FTS5 candidate retrieval (try primary query + Hebrew alias / produce singular if applicable)
            candidate_rows: dict[str, sqlite3.Row] = {}
            queries_to_run = [q_norm]
            if he_alias:
                queries_to_run.append(_normalize_search_text(he_alias))
            sing = produce_singular_query(q_norm)
            if sing and _normalize_search_text(sing) not in queries_to_run:
                queries_to_run.append(_normalize_search_text(sing))

            produce_clause = "" if include_produce else "AND p.is_produce = 0"
            for q_try in queries_to_run:
                fts_expr = self._build_fts_expr(q_try)
                if not fts_expr:
                    continue
                try:
                    rows = conn.execute(
                        f"""
                        SELECT p.*
                        FROM products_fts f
                        JOIN products p ON p.id = f.id
                        WHERE products_fts MATCH ?
                        {produce_clause}
                        ORDER BY p.is_produce DESC, p.chain_count DESC, length(p.name) ASC
                        LIMIT 180
                        """,
                        (fts_expr,),
                    ).fetchall()
                    for r in rows:
                        candidate_rows.setdefault(r["id"], r)
                except sqlite3.OperationalError:
                    continue

            # 3. Fallback LIKE search if FTS returned too few candidates (e.g. 1-char suffix or quote quirk)
            if len(candidate_rows) < 5:
                like_toks = [t for t in (he_alias or q_norm).split() if len(t) >= 2][:4]
                if like_toks:
                    where = " AND ".join("(search_text LIKE ? OR aliases LIKE ?)" for _ in like_toks)
                    params: list[Any] = []
                    for t in like_toks:
                        params.extend([f"%{t}%", f"%{t}%"])
                    rows = conn.execute(
                        f"""
                        SELECT * FROM products
                        WHERE {where}
                        {"AND is_produce = 0" if not include_produce else ""}
                        ORDER BY is_produce DESC, chain_count DESC, length(name) ASC
                        LIMIT 80
                        """,
                        params,
                    ).fetchall()
                    for r in rows:
                        candidate_rows.setdefault(r["id"], r)

        if not candidate_rows:
            return []

        # 4. Score & rank candidates: combine textual precision + Israeli mainstream popularity (chain_count)!
        effective_q = _normalize_search_text(he_alias or raw)
        q_tokens = [t for t in effective_q.split() if t]
        q_pcts = [t for t in q_tokens if t.endswith("%")]
        q_is_produce = produce_singular_query(effective_q) is not None or produce_singular_query(q_norm) is not None

        scored: list[tuple[float, CatalogProduct]] = []
        for r in candidate_rows.values():
            prod = self._row_to_product(r)
            st = r["search_text"] or ""
            al = r["aliases"] or ""
            br = _normalize_search_text(prod.brand or "")
            combined = f"{st} {br} {al}"
            st_tokens = st.split()

            score = 0.0

            # Exact / prefix match on display name (HUGE boost so "חלב 3%" starts with "חלב 3%"!)
            if st == effective_q:
                score += 95.0
            elif st.startswith(effective_q):
                score += 65.0
            elif q_tokens and st.startswith(q_tokens[0]):
                score += 42.0
            elif effective_q in st:
                score += 28.0

            # Token match coverage in primary display name (vs only in aliases)
            if q_tokens:
                exact_in_name = 0
                prefix_in_name = 0
                in_combined = 0
                for qt in q_tokens:
                    if qt in st_tokens:
                        exact_in_name += 1
                        in_combined += 1
                    elif any(t.startswith(qt) for t in st_tokens):
                        prefix_in_name += 1
                        in_combined += 1
                    elif qt in combined:
                        in_combined += 1
                n_q = len(q_tokens)
                score += 36.0 * (exact_in_name / n_q)
                score += 22.0 * (prefix_in_name / n_q)
                score += 12.0 * (in_combined / n_q)

                # Penalize missing requested fat/concentration percentage (e.g. typed "חלב 3%" -> penalize "חלב 1%")
                for pct in q_pcts:
                    if pct in st or pct in al:
                        score += 18.0
                    else:
                        score -= 30.0

            # Popularity signal: chain_count (1..8) floats mainstream staples above obscure niche SKUs!
            # Scale: 8 chains -> +56, 6 -> +44, 4 -> +30, 2 -> +14, 1 -> +0
            if prod.is_produce:
                # Boost curated fresh produce strongly when query matches a produce name/prefix
                if q_is_produce or (q_tokens and any(t.startswith(q_tokens[0]) for t in (st + " " + al).split())):
                    score += 78.0
                else:
                    score += 15.0
            else:
                score += min(prod.chain_count - 1, 7) * 8.0
                # Slight bonus for non-private-label national staples when chain_count ties
                if not prod.is_private_label:
                    score += 4.0

            # Conciseness & standard pack bonus (short clean names beat weird verbose multipacks)
            score -= min(len(prod.name), 90) * 0.14
            # Slight fuzzy blend for typo / word-order nuance
            score += 0.15 * fuzz.token_set_ratio(effective_q, st)

            scored.append((score, prod))

        scored.sort(key=lambda pair: (-pair[0], -pair[1].chain_count, len(pair[1].name)))

        results: list[dict[str, Any]] = []
        for sc, prod in scored[:limit]:
            d = prod.to_dict()
            d["relevance_score"] = round(sc, 1)
            results.append(d)
        return results

    def match_bulk(self, lines: list[str], *, alts_limit: int = 4) -> list[dict[str, Any]]:
        """Auto-match pasted free-text shopping list lines to closed-catalog items."""
        trailing_kg_re = re.compile(r"\s+(\d+(?:\.\d+)?)\s*(?:ק[\"״']?ג|קילו|kg)\s*$", re.IGNORECASE)
        out: list[dict[str, Any]] = []
        for raw_line in lines:
            text = (raw_line or "").strip()
            if not text:
                continue
            parsed = parse_grocery_line(text)
            q = parsed.query or text
            qty = parsed.quantity
            unit = parsed.unit
            # Support trailing weight like 'עגבניות 1.5 ק"ג'
            m_kg = trailing_kg_re.search(q)
            if m_kg and qty == 1.0 and unit == "unit":
                q_without_kg = q[: m_kg.start()].strip()
                kg_hits = self.search(q_without_kg, limit=alts_limit + 1)
                if kg_hits and kg_hits[0].get("is_produce"):
                    q = q_without_kg
                    qty = float(m_kg.group(1))
                    unit = "kg"
                    hits = kg_hits
                else:
                    hits = self.search(q, limit=alts_limit + 1)
            else:
                hits = self.search(q, limit=alts_limit + 1)
            best = hits[0] if hits else None
            alts = hits[1 : alts_limit + 1] if len(hits) > 1 else []
            confidence = "none"
            if best:
                sc = float(best.get("relevance_score") or 0)
                if sc >= 115:
                    confidence = "high"
                elif sc >= 75:
                    confidence = "medium"
                else:
                    confidence = "low"
            out.append(
                {
                    "raw": text,
                    "parsed_query": q,
                    "quantity": qty,
                    "unit": best["unit"] if best and unit == "unit" and best["is_produce"] else unit,
                    "confidence": confidence,
                    "best": best,
                    "alternatives": alts,
                }
            )
        return out
