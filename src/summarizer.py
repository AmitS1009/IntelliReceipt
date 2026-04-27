"""
summarizer.py
=============
Financial summary generator for the Receipt OCR Pipeline.

Reads all per-receipt JSON outputs and produces a summary report:
  - Total spend across all receipts
  - Number of transactions processed
  - Spend breakdown per store
  - Average confidence scores
  - Flagged / low-quality receipts

Output: outputs/summary.json
"""

import json
import os
from pathlib import Path
from typing import Optional
from collections import defaultdict


# ── Constants ─────────────────────────────────────────────────────────────────
LOW_CONF_THRESHOLD = 0.70
UNKNOWN_STORE = "Unknown Store"


def _safe_float(value: Optional[str]) -> Optional[float]:
    """Parse a price string to float, return None if invalid."""
    if value is None:
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def generate_summary(json_dir: str) -> dict:
    """
    Read all receipt JSON files from json_dir and compute financial summary.

    Args:
        json_dir: Path to directory containing per-receipt JSON files.

    Returns:
        Summary dict.
    """
    json_path = Path(json_dir)
    json_files = sorted(json_path.glob("*.json"))

    if not json_files:
        return {"error": f"No JSON files found in {json_dir}"}

    # ── Aggregation state ─────────────────────────────────────────────────────
    total_spend = 0.0
    num_transactions = 0
    num_parsed = 0
    num_failed = 0
    spend_per_store = defaultdict(float)
    count_per_store = defaultdict(int)

    total_confidence_sum = 0.0
    total_store_conf_sum = 0.0
    total_date_conf_sum  = 0.0
    total_amount_conf_sum = 0.0

    flagged_receipts = []
    no_total_receipts = []
    low_quality_receipts = []

    transactions = []

    for jf in json_files:
        try:
            with open(jf, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            num_failed += 1
            continue

        num_parsed += 1

        # ── Extract fields ────────────────────────────────────────────────────
        image_name = data.get("image", jf.stem)

        store_field  = data.get("store_name", {})
        date_field   = data.get("date", {})
        total_field  = data.get("total_amount", {})
        overall_conf = data.get("overall_confidence", 0.0)
        flags        = data.get("low_confidence_flags", [])

        store_name   = store_field.get("value") if isinstance(store_field, dict) else store_field
        store_conf   = store_field.get("confidence", 0.0) if isinstance(store_field, dict) else 0.0
        date_val     = date_field.get("value") if isinstance(date_field, dict) else date_field
        date_conf    = date_field.get("confidence", 0.0) if isinstance(date_field, dict) else 0.0
        total_val    = total_field.get("value") if isinstance(total_field, dict) else total_field
        total_conf   = total_field.get("confidence", 0.0) if isinstance(total_field, dict) else 0.0

        store_key = (store_name or UNKNOWN_STORE).strip().upper()

        # ── Accumulate spend ──────────────────────────────────────────────────
        amount = _safe_float(total_val)
        if amount is not None and amount > 0:
            total_spend += amount
            num_transactions += 1
            spend_per_store[store_key] += amount
            count_per_store[store_key] += 1
        else:
            no_total_receipts.append(image_name)

        # ── Confidence aggregation ────────────────────────────────────────────
        total_confidence_sum  += overall_conf
        total_store_conf_sum  += store_conf
        total_date_conf_sum   += date_conf
        total_amount_conf_sum += total_conf

        # ── Flag tracking ─────────────────────────────────────────────────────
        if flags:
            flagged_receipts.append({"image": image_name, "flags": flags})
        if overall_conf < LOW_CONF_THRESHOLD:
            low_quality_receipts.append({"image": image_name, "confidence": overall_conf})

        transactions.append({
            "image":              image_name,
            "store":              store_name,
            "date":               date_val,
            "total":              total_val,
            "overall_confidence": overall_conf,
            "flags":              flags,
        })

    # ── Build summary ─────────────────────────────────────────────────────────
    n = num_parsed if num_parsed > 0 else 1  # avoid div-by-zero

    spend_breakdown = []
    for store, amount in sorted(spend_per_store.items(), key=lambda x: -x[1]):
        spend_breakdown.append({
            "store":              store,
            "total_spend":        round(amount, 2),
            "transaction_count":  count_per_store[store],
            "average_spend":      round(amount / count_per_store[store], 2),
        })

    summary = {
        "summary": {
            "total_spend":              round(total_spend, 2),
            "num_receipts_processed":   num_parsed,
            "num_receipts_failed":      num_failed,
            "num_transactions_with_total": num_transactions,
            "num_receipts_no_total":    len(no_total_receipts),
            "receipts_no_total":        no_total_receipts,
            "average_transaction_value": round(total_spend / num_transactions, 2) if num_transactions > 0 else 0.0,
        },
        "average_confidence_scores": {
            "overall":      round(total_confidence_sum / n, 4),
            "store_name":   round(total_store_conf_sum / n, 4),
            "date":         round(total_date_conf_sum / n, 4),
            "total_amount": round(total_amount_conf_sum / n, 4),
        },
        "spend_per_store": spend_breakdown,
        "quality_report": {
            "total_flagged_receipts":     len(flagged_receipts),
            "total_low_quality_receipts": len(low_quality_receipts),
            "flagged":                    flagged_receipts[:20],   # cap for readability
            "low_quality":                low_quality_receipts[:20],
        },
        "transactions": transactions,
    }

    return summary


def save_summary(summary: dict, output_path: str) -> None:
    """Write summary dict to JSON file."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"  ✓ Summary saved → {output_path}")
