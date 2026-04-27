"""
pipeline.py
===========
Orchestration module for the Receipt OCR Pipeline.

Ties together:
  preprocessor → ocr_engine → extractor → confidence → JSON output

Handles:
  - Per-image error recovery (one failed image doesn't stop the pipeline)
  - Progress tracking via tqdm
  - Output directory management
  - Edge cases (blank images, zero-byte files, unsupported formats)
"""

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Optional, List

try:
    from tqdm import tqdm
    TQDM_AVAILABLE = True
except ImportError:
    TQDM_AVAILABLE = False

from src.preprocessor import preprocess_image
from src.ocr_engine import run_ocr
from src.extractor import extract_all
from src.confidence import compute_confidence


# ── Supported image extensions ────────────────────────────────────────────────
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}


def _build_output_json(image_path: Path, confidence_result: dict) -> dict:
    """Assemble the final per-receipt JSON document."""
    return {
        "image":                image_path.name,
        "store_name":           confidence_result["store_name"],
        "date":                 confidence_result["date"],
        "items":                confidence_result["items"],
        "total_amount":         confidence_result["total_amount"],
        "overall_confidence":   confidence_result["overall_confidence"],
        "low_confidence_flags": confidence_result["low_confidence_flags"],
        "mean_ocr_confidence":  confidence_result["mean_ocr_confidence"],
        "ocr_engine":           confidence_result["ocr_engine"],
    }


def _build_error_json(image_path: Path, error_msg: str) -> dict:
    """Build a JSON record for a failed image."""
    null_field = {"value": None, "confidence": 0.0, "flagged": True}
    return {
        "image":                image_path.name,
        "store_name":           null_field,
        "date":                 null_field,
        "items":                [],
        "total_amount":         null_field,
        "overall_confidence":   0.0,
        "low_confidence_flags": ["store_name", "date", "total_amount", "items"],
        "mean_ocr_confidence":  0.0,
        "ocr_engine":           "none",
        "error":                error_msg,
    }


def process_single_image(
    image_path: str,
    output_json_path: Optional[str] = None,
    verbose: bool = False,
) -> dict:
    """
    Run the full pipeline on a single receipt image.

    Args:
        image_path:       Path to input image.
        output_json_path: If provided, write JSON result to this path.
        verbose:          Print debug info.

    Returns:
        Result dict (same structure as the output JSON).
    """
    path = Path(image_path)

    try:
        # ── Validate image ────────────────────────────────────────────────────
        if not path.exists():
            raise FileNotFoundError(f"File not found: {image_path}")
        if path.stat().st_size == 0:
            raise ValueError("File is empty (zero bytes)")
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported format: {path.suffix}")

        # ── Stage 1: Preprocessing ────────────────────────────────────────────
        if verbose:
            print(f"  [1/4] Preprocessing {path.name}...")
        preprocessed = preprocess_image(str(path))

        # ── Stage 2: OCR ──────────────────────────────────────────────────────
        if verbose:
            print(f"  [2/4] Running OCR...")
        ocr_result = run_ocr(preprocessed)

        # Edge case: empty OCR output
        if not ocr_result.get("text", "").strip():
            if verbose:
                print("  ⚠  OCR returned empty text")
            result = _build_error_json(path, "OCR returned empty text")
        else:
            # ── Stage 3: Extraction ───────────────────────────────────────────
            if verbose:
                print(f"  [3/4] Extracting fields...")
            extraction = extract_all(ocr_result)

            # ── Stage 4: Confidence scoring ───────────────────────────────────
            if verbose:
                print(f"  [4/4] Computing confidence scores...")
            confidence_result = compute_confidence(extraction, ocr_result)

            result = _build_output_json(path, confidence_result)

    except Exception as e:
        error_msg = f"{type(e).__name__}: {str(e)}"
        if verbose:
            traceback.print_exc()
        result = _build_error_json(path, error_msg)

    # ── Write output JSON ─────────────────────────────────────────────────────
    if output_json_path:
        Path(output_json_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_json_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

    return result


def process_dataset(
    dataset_dir: str,
    output_dir: str,
    limit: Optional[int] = None,
    verbose: bool = False,
    force_engine: str = "auto",
) -> List[dict]:
    """
    Process all images in a dataset directory.

    Args:
        dataset_dir:  Path to directory with receipt images.
        output_dir:   Path to output directory.
        limit:        Process only first N images (for testing).
        verbose:      Enable verbose output per image.
        force_engine: "tesseract" | "easyocr" | "auto"

    Returns:
        List of result dicts for all processed images.
    """
    dataset_path = Path(dataset_dir)
    json_output_dir = Path(output_dir) / "json"
    json_output_dir.mkdir(parents=True, exist_ok=True)

    # Collect all valid image files
    image_files = sorted([
        f for f in dataset_path.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ])

    if limit:
        image_files = image_files[:limit]

    total = len(image_files)
    print(f"\n{'='*60}")
    print(f"  Receipt OCR Pipeline")
    print(f"  Processing {total} images from: {dataset_dir}")
    print(f"  Output directory: {output_dir}")
    print(f"{'='*60}\n")

    results = []
    success_count = 0
    error_count = 0
    flagged_count = 0

    iterator = tqdm(image_files, desc="Processing", unit="img") if TQDM_AVAILABLE else image_files

    for image_path in iterator:
        json_output = json_output_dir / f"{image_path.stem}.json"

        if not TQDM_AVAILABLE:
            idx = image_files.index(image_path) + 1
            print(f"[{idx:>4}/{total}] {image_path.name}", end="  ")

        result = process_single_image(
            str(image_path),
            output_json_path=str(json_output),
            verbose=verbose,
        )
        results.append(result)

        if "error" in result:
            error_count += 1
            if not TQDM_AVAILABLE:
                print("✗ ERROR")
        else:
            success_count += 1
            if result.get("low_confidence_flags"):
                flagged_count += 1
            if not TQDM_AVAILABLE:
                conf = result.get("overall_confidence", 0)
                flags = result.get("low_confidence_flags", [])
                flag_str = f"  ⚑ {','.join(flags)}" if flags else ""
                print(f"✓  conf={conf:.2f}{flag_str}")

    print(f"\n{'='*60}")
    print(f"  Results:")
    print(f"    ✓ Processed successfully: {success_count}/{total}")
    print(f"    ✗ Errors:                {error_count}/{total}")
    print(f"    ⚑ Low-confidence fields: {flagged_count}/{total}")
    print(f"    JSON files written to:   {json_output_dir}")
    print(f"{'='*60}\n")

    return results
