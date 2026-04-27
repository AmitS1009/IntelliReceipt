"""
confidence.py
=============
Confidence scoring module for the Receipt OCR Pipeline.

Computes field-level and document-level confidence scores:

  - OCR-level:   Mean word confidence from the OCR engine (0–1).
  - Field-level: Weighted combination of:
                   • OCR confidence
                   • Pattern validation (date regex, currency format)
                   • Keyword proximity (TOTAL, AMOUNT, etc.)
                   • Heuristic bonuses (known stores, position)

  - Flags fields with confidence < LOW_CONFIDENCE_THRESHOLD.
  - Handles missing / None fields gracefully.

Output format:
{
    "store_name":   {"value": ..., "confidence": float, "flagged": bool},
    "date":         {"value": ..., "confidence": float, "flagged": bool},
    "total_amount": {"value": ..., "confidence": float, "flagged": bool},
    "items": [
        {"name": ..., "price": ..., "confidence": float, "flagged": bool}
    ],
    "overall_confidence":    float,
    "low_confidence_flags":  list[str],
    "mean_ocr_confidence":   float,
    "ocr_engine":            str,
}
"""

import re
from typing import Any, Optional

# ── Constants ─────────────────────────────────────────────────────────────────
LOW_CONFIDENCE_THRESHOLD = 0.70   # Fields below this are flagged
ITEM_CONFIDENCE_THRESHOLD = 0.60  # Lower bar for item lines


# ══════════════════════════════════════════════════════════════════════════════
# Validation Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _validate_date(date_str: Optional[str]) -> float:
    """
    Return pattern-validation score for a date string.
    Already-parsed ISO dates (YYYY-MM-DD) score 1.0.
    """
    if not date_str:
        return 0.0
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', date_str):
        # Additional sanity: month 01-12, day 01-31
        parts = date_str.split("-")
        try:
            _, m, d = int(parts[0]), int(parts[1]), int(parts[2])
            if 1 <= m <= 12 and 1 <= d <= 31:
                return 1.0
        except (ValueError, IndexError):
            pass
        return 0.7
    return 0.4


def _validate_price(price_str: Optional[str]) -> float:
    """Return format-validation score for a price string."""
    if not price_str:
        return 0.0
    # Valid: digits with optional decimal (up to 2 places)
    if re.fullmatch(r'\d+\.\d{2}', price_str):
        try:
            val = float(price_str)
            if 0.01 <= val <= 999_999.99:
                return 1.0
        except ValueError:
            pass
    if re.fullmatch(r'\d+\.\d{1}', price_str):
        return 0.75
    if re.fullmatch(r'\d+', price_str):
        return 0.60
    return 0.30


def _validate_store_name(name: Optional[str]) -> float:
    """Return heuristic validation score for a store name."""
    if not name:
        return 0.0
    name = name.strip()
    if len(name) < 2:
        return 0.1
    if len(name) > 80:
        return 0.2
    # Penalise if looks like an address or phone number
    if re.search(r'\d{5}', name):      # ZIP
        return 0.2
    if re.search(r'\(\d{3}\)', name):  # Phone
        return 0.2
    alpha_ratio = sum(c.isalpha() or c.isspace() for c in name) / len(name)
    return min(1.0, 0.5 + alpha_ratio * 0.5)


# ══════════════════════════════════════════════════════════════════════════════
# Field-Level Confidence Computation
# ══════════════════════════════════════════════════════════════════════════════

def score_store_name(extraction: dict, ocr_conf: float) -> float:
    """
    Weighted score for store name:
      40% OCR confidence
      30% Extractor heuristic confidence (from extractor.py)
      30% Name format validation
    """
    raw = extraction.get("raw")
    ext_conf = extraction.get("confidence", 0.0)
    fmt_val = _validate_store_name(raw)

    score = 0.40 * ocr_conf + 0.30 * ext_conf + 0.30 * fmt_val

    # Bonus if already confirmed as known store
    if ext_conf >= 0.85:
        score = min(1.0, score + 0.05)

    return round(min(1.0, max(0.0, score)), 4)


def score_date(extraction: dict, ocr_conf: float) -> float:
    """
    Weighted score for date:
      35% OCR confidence
      65% Pattern validation (date format strength)
    """
    raw = extraction.get("raw")
    ext_conf = extraction.get("confidence", 0.0)
    fmt_val = _validate_date(raw)

    score = 0.35 * ocr_conf + 0.65 * fmt_val

    # If extractor matched a high-confidence pattern, boost slightly
    if ext_conf >= 0.85:
        score = min(1.0, score + 0.05)

    return round(min(1.0, max(0.0, score)), 4)


def score_total_amount(extraction: dict, ocr_conf: float) -> float:
    """
    Weighted score for total amount:
      25% OCR confidence
      40% Keyword proximity (from extractor keyword priority)
      35% Currency format validation
    """
    raw = extraction.get("raw")
    ext_conf = extraction.get("confidence", 0.0)  # keyword priority score
    fmt_val = _validate_price(raw)

    # Keyword bonus: if matched a high-specificity keyword
    kw = extraction.get("keyword", "")
    kw_upper = kw.upper()
    if any(k in kw_upper for k in ["GRAND TOTAL", "TOTAL DUE", "AMOUNT DUE", "BALANCE DUE"]):
        kw_bonus = 0.10
    elif "TOTAL" in kw_upper or "AMOUNT" in kw_upper:
        kw_bonus = 0.05
    else:
        kw_bonus = 0.0

    score = 0.25 * ocr_conf + 0.40 * ext_conf + 0.35 * fmt_val + kw_bonus

    return round(min(1.0, max(0.0, score)), 4)


def score_item(item: dict, ocr_conf: float) -> float:
    """
    Score an individual line item.
      50% OCR confidence
      50% Price format validation
    """
    price_val = _validate_price(item.get("price"))
    name_val = _validate_store_name(item.get("name"))  # reuse generic text validator

    score = 0.50 * ocr_conf + 0.30 * price_val + 0.20 * name_val

    return round(min(1.0, max(0.0, score)), 4)


# ══════════════════════════════════════════════════════════════════════════════
# Document-Level Confidence
# ══════════════════════════════════════════════════════════════════════════════

def _overall_document_confidence(field_scores: dict) -> float:
    """
    Weighted average of field confidence scores.
    Total amount is most important, then date, then store, then items.
    """
    weights = {
        "total_amount": 0.40,
        "date":         0.25,
        "store_name":   0.25,
        "items":        0.10,
    }

    total_weight = 0.0
    weighted_sum = 0.0

    for field, weight in weights.items():
        score = field_scores.get(field)
        if score is not None:
            weighted_sum += weight * score
            total_weight += weight

    if total_weight == 0:
        return 0.0
    return round(weighted_sum / total_weight, 4)


# ══════════════════════════════════════════════════════════════════════════════
# Main Confidence Scoring Entry Point
# ══════════════════════════════════════════════════════════════════════════════

def compute_confidence(extraction: dict, ocr_result: dict) -> dict:
    """
    Compute full confidence report for a receipt.

    Args:
        extraction: Output from extractor.extract_all()
        ocr_result: Output from ocr_engine.run_ocr()

    Returns:
        Confidence-annotated result dict matching the required JSON schema.
    """
    ocr_conf = ocr_result.get("mean_confidence", 0.5)
    engine = ocr_result.get("engine", "unknown")

    # ── Field scores ──────────────────────────────────────────────────────────
    store_score = score_store_name(extraction["store_name"], ocr_conf)
    date_score  = score_date(extraction["date"], ocr_conf)
    total_score = score_total_amount(extraction["total_amount"], ocr_conf)

    items_raw = extraction.get("items", [])
    scored_items = []
    item_scores = []
    for item in items_raw:
        item_conf = score_item(item, ocr_conf)
        item_scores.append(item_conf)
        scored_items.append({
            "name":       item.get("name"),
            "price":      item.get("price"),
            "confidence": item_conf,
            "flagged":    item_conf < ITEM_CONFIDENCE_THRESHOLD,
        })

    mean_item_score = (sum(item_scores) / len(item_scores)) if item_scores else None

    # ── Overall document confidence ───────────────────────────────────────────
    field_scores = {
        "store_name":   store_score,
        "date":         date_score,
        "total_amount": total_score,
        "items":        mean_item_score,
    }
    overall = _overall_document_confidence(field_scores)

    # ── Flagging ──────────────────────────────────────────────────────────────
    flags = []
    if store_score < LOW_CONFIDENCE_THRESHOLD or extraction["store_name"]["raw"] is None:
        flags.append("store_name")
    if date_score < LOW_CONFIDENCE_THRESHOLD or extraction["date"]["raw"] is None:
        flags.append("date")
    if total_score < LOW_CONFIDENCE_THRESHOLD or extraction["total_amount"]["raw"] is None:
        flags.append("total_amount")
    if mean_item_score is not None and mean_item_score < ITEM_CONFIDENCE_THRESHOLD:
        flags.append("items")

    # ── Assemble output dict ──────────────────────────────────────────────────
    return {
        "store_name": {
            "value":      extraction["store_name"]["raw"],
            "confidence": store_score,
            "flagged":    "store_name" in flags,
        },
        "date": {
            "value":      extraction["date"]["raw"],
            "confidence": date_score,
            "flagged":    "date" in flags,
        },
        "total_amount": {
            "value":      extraction["total_amount"]["raw"],
            "confidence": total_score,
            "flagged":    "total_amount" in flags,
        },
        "items":                scored_items,
        "overall_confidence":   overall,
        "low_confidence_flags": flags,
        "mean_ocr_confidence":  round(ocr_conf, 4),
        "ocr_engine":           engine,
    }
