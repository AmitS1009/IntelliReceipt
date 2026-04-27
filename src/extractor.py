"""
extractor.py
============
Key information extraction from OCR text for the Receipt OCR Pipeline.

Extracts:
  - Store / Vendor Name
  - Date of Transaction
  - List of Items with individual prices
  - Total Amount

Uses a combination of:
  - Regex pattern matching
  - Keyword heuristics ("TOTAL", "TAX", "SUBTOTAL", etc.)
  - Positional heuristics (store name = first meaningful line)
  - Known store-name dictionary for validation
  - Price sanity checks (max $9999, no pure digit strings like barcodes)

Returns structured dict matching the required JSON schema.
"""

import re
from typing import Optional, List
from datetime import datetime


# ══════════════════════════════════════════════════════════════════════════════
# Regex Patterns
# ══════════════════════════════════════════════════════════════════════════════

# Price pattern — requires a decimal point with 1–2 digits, OR currency symbol prefix.
# This stops bare integers like "1789" or "3178" being treated as prices.
# Valid:  $12.99   3.99   12,345.67   ₹100.00   14.00
# Invalid: 1789    003178   94135
PRICE_RE = re.compile(
    r"""
    (?:                             # Currency prefix (makes decimal optional)
        [$£€₹¥]|Rs\.?|USD|INR
    )
    \s*(\d{1,5}(?:[,\.]\d{3})*(?:[,\.]\d{1,2})?)   # Amount after symbol
    |
    (?<!\d)                         # No digit immediately before
    (\d{1,4}(?:,\d{3})*\.\d{1,2})  # Amount WITH decimal (required, no symbol)
    (?!\d)                          # No digit immediately after
    """,
    re.VERBOSE
)

# Standalone price at end of line: "Item Name     12.99"
# Requires decimal portion to avoid matching barcodes
LINE_PRICE_RE = re.compile(
    r"""
    ^(.+?)\s{2,}                                    # Item name (needs 2+ spaces before price)
    (?:[$£€₹¥]?\s*(\d{1,4}(?:,\d{3})*\.\d{1,2}))  # Price WITH decimal
    \s*$
    """,
    re.VERBOSE
)

# Date patterns (many formats)
DATE_PATTERNS = [
    # ISO: 2023-11-15, 2023/11/15
    (re.compile(r'\b(\d{4}[-/]\d{1,2}[-/]\d{1,2})\b'), "%Y-%m-%d"),
    # US: 11/15/2023, 11-15-2023
    (re.compile(r'\b(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b'), "%m/%d/%Y"),
    # EU: 15.11.2023
    (re.compile(r'\b(\d{1,2}[.]\d{1,2}[.]\d{4})\b'), "%d.%m.%Y"),
    # Short year: 11/15/23
    (re.compile(r'\b(\d{1,2}[/-]\d{1,2}[/-]\d{2})\b'), "%m/%d/%y"),
    # Named month: Nov 15, 2023 / 15 Nov 2023
    (re.compile(r'\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4})\b', re.IGNORECASE), None),
    (re.compile(r'\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4})\b', re.IGNORECASE), None),
]

# Total / Grand Total keywords (ordered by priority)
TOTAL_KEYWORDS = [
    r'\bGRAND\s+TOTAL\b',
    r'\bTOTAL\s+DUE\b',
    r'\bAMOUNT\s+DUE\b',
    r'\bBALANCE\s+DUE\b',
    r'\bNET\s+TOTAL\b',
    r'\bTOTAL\s+AMOUNT\b',
    r'\bORDER\s+TOTAL\b',
    r'\bTOTAL\b',
    r'\bAMOUNT\b',
]

# Lines to exclude from item list
EXCLUDED_ITEM_KEYWORDS = re.compile(
    r'\b(TAX|GST|VAT|SUBTOTAL|SUB\s*TOTAL|DISCOUNT|TIP|GRATUITY|CHANGE|CASH|CREDIT|DEBIT|TOTAL|AMOUNT|DUE|BALANCE|SAVINGS?|POINTS?|LOYALTY|RECEIPT|TRANSACTION|STORE|THANK|WELCOME|PLEASE|CALL|VISIT|CUSTOMER|SERVICE|RETURN|POLICY|MEMBER|CARD|PHONE|TEL|FAX|WWW|HTTP|EMAIL|PRICE|ITEMS?\s+SOLD|REGISTER|OPERATOR|CASHIER|VOID|REFUND)\b',
    re.IGNORECASE
)

# Lines that look like barcodes / IDs — mostly digits, long
BARCODE_LINE_RE = re.compile(r'^\W*\d{5,}\W*$')

# Known store names for boosting confidence
KNOWN_STORES = {
    "walmart", "target", "costco", "kroger", "safeway", "albertsons",
    "whole foods", "trader joe", "publix", "walgreens", "cvs", "rite aid",
    "dollar general", "dollar tree", "family dollar", "aldi", "lidl",
    "mcdonald", "subway", "starbucks", "dunkin", "domino", "pizza hut",
    "kfc", "burger king", "wendy", "chipotle", "panera", "amazon",
    "home depot", "lowe", "best buy", "ikea", "macy", "nordstrom",
    "gap", "old navy", "forever 21", "h&m", "zara", "sears",
    "shell", "bp", "exxon", "chevron", "mobil", "circle k", "7-eleven",
    "sprouts", "heb", "meijer", "giant", "stop & shop", "food lion",
    "harris teeter", "winn dixie", "rite aid", "duane reade",
    "petsmart", "petco", "office depot", "staples", "michaels",
    "ross", "tjmaxx", "marshalls", "burlington", "kohls", "jcpenney",
}

# Reasonable price range for a single receipt total
MAX_ITEM_PRICE = 9_999.99
MAX_TOTAL_PRICE = 9_999.99
MIN_PRICE      = 0.01


# ══════════════════════════════════════════════════════════════════════════════
# Helper Functions
# ══════════════════════════════════════════════════════════════════════════════

def _clean_price(raw: str) -> Optional[str]:
    """
    Normalise a matched price string → 'NNN.NN' or None if invalid.
    Enforces min/max range to reject barcodes and typos.
    """
    if not raw:
        return None
    raw = raw.strip().replace(",", "")
    try:
        value = float(raw)
        if MIN_PRICE <= value <= MAX_ITEM_PRICE:
            return f"{value:.2f}"
    except ValueError:
        pass
    return None


def _extract_prices_from_match(m: re.Match) -> Optional[str]:
    """Pull whichever capture group matched in PRICE_RE."""
    raw = m.group(1) or m.group(2)
    return _clean_price(raw) if raw else None


def _find_prices_in_line(line: str) -> List[str]:
    """Return all valid price strings found in a line."""
    prices = []
    for match in PRICE_RE.finditer(line):
        p = _extract_prices_from_match(match)
        if p:
            prices.append(p)
    return prices


def _is_barcode_or_id_line(line: str) -> bool:
    """Return True if the line looks like a barcode, ID, or tracking number."""
    stripped = line.strip()
    # Mostly digits (>60% digit chars) and long
    if len(stripped) >= 6:
        digit_ratio = sum(c.isdigit() for c in stripped) / len(stripped)
        if digit_ratio > 0.7:
            return True
    return bool(BARCODE_LINE_RE.match(stripped))


def _parse_date(date_str: str) -> Optional[str]:
    """Try multiple date formats; return ISO string or None."""
    date_str = date_str.strip()
    named_month_fmts = [
        "%d %B %Y", "%d %b %Y", "%d %b. %Y",
        "%B %d, %Y", "%b %d, %Y", "%b. %d, %Y",
        "%B %d %Y", "%b %d %Y",
    ]
    for fmt in named_month_fmts:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    numeric_fmts = [
        "%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y",
        "%m-%d-%Y", "%d-%m-%Y", "%d.%m.%Y",
        "%m/%d/%y", "%d/%m/%y",
    ]
    for fmt in numeric_fmts:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def _is_likely_store_name(line: str) -> bool:
    """Heuristic: store names are short, mostly alphabetic, no prices/barcodes."""
    line = line.strip()
    if not line or len(line) < 2 or len(line) > 60:
        return False
    if _is_barcode_or_id_line(line):
        return False
    # Exclude lines with ZIP, dates, prices, URLs
    if re.search(r'\d{5,}', line):          # 5+ consecutive digits = ZIP/barcode
        return False
    if re.search(r'\d{1,2}[/-]\d{1,2}', line):  # Date fragment
        return False
    if re.search(r'[$£€₹¥]\s*\d', line):    # Currency + digit = price
        return False
    if re.search(r'\d+\.\d{2}', line):      # Decimal price
        return False
    if re.search(r'(www\.|http|\.com|@)', line, re.IGNORECASE):  # URL/email
        return False
    # Must have reasonable alpha ratio
    alpha_ratio = sum(c.isalpha() or c.isspace() for c in line) / max(len(line), 1)
    return alpha_ratio > 0.55


def _clean_store_name(name: str) -> str:
    """Strip leading punctuation/noise from a store name candidate."""
    # Remove leading ~, ", ', *, -, =, ~ and similar noise chars
    name = re.sub(r'^[\s~"\'`*\-=|#@!]+', '', name)
    name = re.sub(r'[\s~"\'`*\-=|#@!]+$', '', name)
    return name.strip()


# ══════════════════════════════════════════════════════════════════════════════
# Main Extraction Functions
# ══════════════════════════════════════════════════════════════════════════════

def extract_store_name(lines: List[str]) -> tuple:
    """
    Extract store/vendor name from OCR text lines.

    Strategy:
      1. Check first 8 lines for known store names (high confidence).
      2. Use first non-empty, non-numeric, non-barcode line as fallback.
      3. Clean leading punctuation/noise from result.

    Returns: (store_name, raw_confidence_score 0.0–1.0)
    """
    candidate = None
    base_conf = 0.3
    known_match = False

    clean_lines = [l.strip() for l in lines if l.strip()]
    if not clean_lines:
        return None, 0.0

    # Phase 1: Known store lookup in first 8 lines
    for line in clean_lines[:8]:
        line_lower = line.lower()
        for store in KNOWN_STORES:
            if store in line_lower:
                candidate = _clean_store_name(line)
                base_conf = 0.90
                known_match = True
                break
        if known_match:
            break

    # Phase 2: Heuristic — first meaningful non-barcode line
    if not candidate:
        for line in clean_lines[:6]:
            if _is_likely_store_name(line):
                candidate = _clean_store_name(line)
                if candidate.isupper() and len(candidate) > 2:
                    base_conf = 0.65
                elif len(candidate) > 3:
                    base_conf = 0.50
                else:
                    base_conf = 0.30
                break

    # Phase 3: Last resort — first line, cleaned
    if not candidate:
        candidate = _clean_store_name(clean_lines[0]) if clean_lines else None
        base_conf = 0.25

    # Final: reject obviously bad candidates
    if candidate and (len(candidate) < 2 or _is_barcode_or_id_line(candidate)):
        candidate = None
        base_conf = 0.0

    return candidate, base_conf


def extract_date(lines: List[str], full_text: str) -> tuple:
    """
    Extract transaction date from OCR text.

    Returns: (iso_date_string, confidence, raw_matched_string)
    """
    for pattern, _ in DATE_PATTERNS:
        for match in pattern.finditer(full_text):
            raw_date = match.group(1)
            parsed = _parse_date(raw_date)
            if parsed:
                try:
                    year = int(parsed[:4])
                    if 1990 <= year <= 2030:
                        return parsed, 0.92, raw_date
                except (ValueError, IndexError):
                    pass

    return None, 0.0, None


def extract_total(lines: List[str]) -> tuple:
    """
    Extract the total amount from OCR text lines.

    Strategy:
      1. Search for lines with TOTAL/AMOUNT keywords + a valid decimal price.
      2. Prefer highest-priority keyword matches.
      3. Fallback: the largest DECIMAL price on the receipt (capped at MAX_TOTAL_PRICE).

    Returns: (total_str, confidence, matched_keyword)
    """
    candidates = []  # (price_float, confidence, keyword, price_str)

    for line in lines:
        line_upper = line.upper()
        for priority, kw in enumerate(TOTAL_KEYWORDS):
            if re.search(kw, line_upper):
                prices = _find_prices_in_line(line)
                if prices:
                    # Among prices on this line, take the last (usually the total)
                    price_str = prices[-1]
                    price_val = float(price_str)
                    if price_val <= MAX_TOTAL_PRICE:
                        kw_conf = 1.0 - (priority * 0.07)
                        candidates.append((price_val, kw_conf, kw.replace(r'\b', '').strip(), price_str))
                break

    if candidates:
        # Sort by keyword confidence descending
        candidates.sort(key=lambda x: -x[1])
        price_val, conf, kw, price_str = candidates[0]
        return price_str, conf, kw

    # Fallback: largest decimal price on the document (capped at $9999)
    all_prices = []
    for line in lines:
        for p in _find_prices_in_line(line):
            try:
                v = float(p)
                if v <= MAX_TOTAL_PRICE:
                    all_prices.append((v, p))
            except ValueError:
                pass

    if all_prices:
        all_prices.sort(key=lambda x: -x[0])
        largest_val, largest_str = all_prices[0]
        return largest_str, 0.25, "fallback_largest_price"

    return None, 0.0, ""


def extract_items(lines: List[str]) -> List[dict]:
    """
    Extract line items (name + price pairs) from OCR text.

    Strategy:
      - Find lines with a trailing DECIMAL price (rejects bare integers)
      - Filter out header/footer keywords, barcodes, and too-short names
      - Each item: {"name": str, "price": str}

    Returns: list of item dicts
    """
    items = []
    seen = set()  # Deduplicate

    for line in lines:
        line = line.strip()
        if not line or len(line) < 4:
            continue

        # Skip excluded keywords
        if EXCLUDED_ITEM_KEYWORDS.search(line):
            continue

        # Skip lines that are mostly digits (barcodes, IDs)
        if _is_barcode_or_id_line(line):
            continue

        # Try primary pattern: "Description    12.99" (2+ spaces before price)
        match = LINE_PRICE_RE.match(line)
        if match:
            name = match.group(1).strip()
            price = _clean_price(match.group(2))
            if price and name and len(name) > 2 and not EXCLUDED_ITEM_KEYWORDS.search(name):
                key = (name[:20], price)
                if key not in seen:
                    seen.add(key)
                    items.append({"name": name, "price": price})
            continue

        # Secondary: line ends with a decimal price, text before it is the name
        prices = _find_prices_in_line(line)
        if len(prices) == 1:
            price_str = prices[0]
            # Remove the price from the end of the line to get the name
            name = re.sub(r'[$£€₹¥]?\s*' + re.escape(price_str) + r'\s*$', '', line).strip()
            name = re.sub(r'\s{2,}', ' ', name).strip()
            if (name and len(name) > 2
                    and not EXCLUDED_ITEM_KEYWORDS.search(name)
                    and not _is_barcode_or_id_line(name)):
                key = (name[:20], price_str)
                if key not in seen:
                    seen.add(key)
                    items.append({"name": name, "price": price_str})

    return items


# ══════════════════════════════════════════════════════════════════════════════
# Unified Extraction Entry Point
# ══════════════════════════════════════════════════════════════════════════════

def extract_all(ocr_result: dict) -> dict:
    """
    Run all extractors on an OCR result dict.

    Args:
        ocr_result: Output from ocr_engine.run_ocr()

    Returns:
        Extraction result dict with store_name, date, total_amount, items, raw_text.
    """
    text = ocr_result.get("text", "")
    lines = ocr_result.get("lines", [])
    if not lines:
        lines = [l for l in text.splitlines() if l.strip()]

    store, store_conf = extract_store_name(lines)
    date_iso, date_conf, date_raw = extract_date(lines, text)
    total, total_conf, total_kw = extract_total(lines)
    items = extract_items(lines)

    return {
        "store_name":   {"raw": store,    "confidence": store_conf},
        "date":         {"raw": date_iso, "confidence": date_conf, "matched": date_raw},
        "total_amount": {"raw": total,    "confidence": total_conf, "keyword": total_kw},
        "items":        items,
        "raw_text":     text,
    }
