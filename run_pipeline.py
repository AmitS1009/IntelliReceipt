#!/usr/bin/env python3
"""
run_pipeline.py
===============
Main entry point for the Receipt OCR Pipeline.

Usage:
    # Process all 371 images
    python3 run_pipeline.py

    # Quick test on first 5 images
    python3 run_pipeline.py --test 5

    # Process with verbose output
    python3 run_pipeline.py --verbose

    # Force specific OCR engine
    python3 run_pipeline.py --engine tesseract

    # Process a single image
    python3 run_pipeline.py --image "AI-OCR dataset/0.jpg"

    # Custom dataset / output directories
    python3 run_pipeline.py --dataset ./my_receipts --output ./my_outputs
"""

import argparse
import json
import os
import sys
from pathlib import Path

# ── Add project root to path ──────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))

from src.pipeline import process_dataset, process_single_image
from src.summarizer import generate_summary, save_summary
from src.report_generator import generate_html_report


# ── Defaults ──────────────────────────────────────────────────────────────────
DEFAULT_DATASET = "AI-OCR dataset"
DEFAULT_OUTPUT  = "outputs"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Receipt OCR Pipeline — Extract structured data from receipt images",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--dataset",  default=DEFAULT_DATASET,
                        help=f"Path to image dataset directory (default: '{DEFAULT_DATASET}')")
    parser.add_argument("--output",   default=DEFAULT_OUTPUT,
                        help=f"Path to output directory (default: '{DEFAULT_OUTPUT}')")
    parser.add_argument("--test",     type=int, metavar="N",
                        help="Process only the first N images (for quick testing)")
    parser.add_argument("--image",    metavar="PATH",
                        help="Process a single image file")
    parser.add_argument("--engine",   choices=["auto", "tesseract", "easyocr"], default="auto",
                        help="OCR engine to use (default: auto)")
    parser.add_argument("--verbose",  action="store_true",
                        help="Enable verbose per-image output")
    parser.add_argument("--no-report", action="store_true",
                        help="Skip HTML report generation")
    return parser.parse_args()


def main():
    args = parse_args()

    print("\n" + "═" * 60)
    print("  🧾  Receipt OCR Pipeline")
    print("═" * 60)

    # ── Single image mode ─────────────────────────────────────────────────────
    if args.image:
        image_path = Path(args.image)
        if not image_path.exists():
            print(f"ERROR: Image not found: {args.image}")
            sys.exit(1)

        output_json = Path(args.output) / "json" / f"{image_path.stem}.json"
        print(f"Processing single image: {args.image}")
        result = process_single_image(
            str(image_path),
            output_json_path=str(output_json),
            verbose=True,
        )
        print("\n── Extracted Data ──────────────────────────────────────")
        print(json.dumps(result, indent=2))
        return

    # ── Batch mode ────────────────────────────────────────────────────────────
    dataset_dir = Path(args.dataset)
    if not dataset_dir.exists():
        print(f"ERROR: Dataset directory not found: {dataset_dir}")
        print(f"  Expected path: {dataset_dir.absolute()}")
        sys.exit(1)

    # Process all images
    results = process_dataset(
        dataset_dir=str(dataset_dir),
        output_dir=args.output,
        limit=args.test,
        verbose=args.verbose,
        force_engine=args.engine,
    )

    # ── Generate financial summary ────────────────────────────────────────────
    print("Generating financial summary...")
    json_dir = Path(args.output) / "json"
    summary = generate_summary(str(json_dir))
    summary_path = Path(args.output) / "summary.json"
    save_summary(summary, str(summary_path))

    # ── Print summary highlights ──────────────────────────────────────────────
    s = summary.get("summary", {})
    print("\n── Financial Summary ──────────────────────────────────────")
    print(f"  Total spend:            ${s.get('total_spend', 0):,.2f}")
    print(f"  Transactions with total: {s.get('num_transactions_with_total', 0)}")
    print(f"  Receipts processed:      {s.get('num_receipts_processed', 0)}")
    print(f"  Receipts failed:         {s.get('num_receipts_failed', 0)}")
    avg_conf = summary.get("average_confidence_scores", {})
    print(f"  Mean overall confidence: {avg_conf.get('overall', 0):.2%}")
    print()

    top_stores = summary.get("spend_per_store", [])[:5]
    if top_stores:
        print("  Top 5 stores by spend:")
        for s_info in top_stores:
            print(f"    {s_info['store']:<30} ${s_info['total_spend']:>10,.2f}  "
                  f"({s_info['transaction_count']} txns)")
    print()

    # ── Generate HTML report ──────────────────────────────────────────────────
    if not args.no_report:
        print("Generating HTML report...")
        report_path = Path(args.output) / "report.html"
        generate_html_report(
            json_dir=str(json_dir),
            summary=summary,
            output_path=str(report_path),
        )
        print(f"  ✓ Report saved → {report_path}")

    print("\n✅ Pipeline complete!")
    print(f"   JSON outputs:    {Path(args.output) / 'json'}")
    print(f"   Summary:         {summary_path}")
    if not args.no_report:
        print(f"   HTML Report:     {Path(args.output) / 'report.html'}")
    print()


if __name__ == "__main__":
    main()
