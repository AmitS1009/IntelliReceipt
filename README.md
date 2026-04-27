# 🧾 IntelliReceipt: Production-Grade AI OCR Pipeline

> **An enterprise-ready, confidence-aware OCR system for extracting structured financial data from semi-structured, noisy, and diverse receipt images.**

Built to handle real-world variations—including blur, skew, poor lighting, and varied layouts—this pipeline leverages a dual-engine OCR architecture (Tesseract + EasyOCR) combined with adaptive image preprocessing and intelligent heuristic extraction. 

## ✨ Key Features & Technical Highlights

- **🧠 Dual-Engine OCR Strategy**: Utilizes Tesseract (LSTM) as the primary engine for high-speed parsing, with an automatic fallback to EasyOCR (Deep Learning) for low-confidence or highly degraded images.
- **🛡️ Adaptive Preprocessing**: Dynamically evaluates image noise (via Laplacian variance) to apply either gentle Gaussian blur or heavy Non-Local Means denoising, preserving sharpness on clean images while rescuing noisy ones. Includes Hough Transform-based skew correction.
- **🎯 Smart Heuristic Extraction**: Goes beyond simple regex. Uses keyword prioritization (e.g., `GRAND TOTAL` > `SUBTOTAL`), spatial heuristics, and a known-store dictionary to accurately identify vendors, dates, items, and totals while ignoring barcodes and IDs.
- **📊 Confidence-Aware Outputs**: Calculates a normalized `0.0 - 1.0` confidence score for *every* extracted field, blending OCR engine confidence with pattern validation and keyword proximity. Flags low-confidence fields for human review.
- **📈 Financial Summarization**: Automatically aggregates processed JSONs into a comprehensive financial summary, including total spend, per-store breakdowns, and quality metrics, visualized in a stunning dark-mode HTML dashboard.
- **🚀 Zero-Crash Orchestration**: Built for batch processing. Fault-tolerant pipeline design ensures that corrupted or unreadable images generate detailed error JSONs without halting the overall process.

## 🏗️ System Architecture

```mermaid
graph TD
    A[Raw Image Dataset] --> B(Adaptive Preprocessor)
    B --> C{OCR Engine Router}
    C -->|Primary| D[Tesseract OCR]
    C -->|Fallback < 40% Conf| E[EasyOCR]
    D --> F(Smart Extractor)
    E --> F
    F --> G(Confidence Scorer)
    G --> H[Structured JSON Output]
    H --> I(Financial Summarizer)
    I --> J[HTML Dashboard & Summary]
```

## 🚀 Quick Start

**Prerequisites:** Python 3.9+ and Tesseract 5.x (`brew install tesseract` or `apt-get install tesseract-ocr`).

```bash
# 1. Environment Setup
bash setup.sh
source venv/bin/activate

# 2. Run the pipeline (Test mode: first 5 images)
python3 run_pipeline.py --test 5

# 3. Process the entire dataset
python3 run_pipeline.py

# 4. View the generated dashboard
open outputs/report.html
```

## 📂 Output Structure

```
outputs/
├── json/                 ← Individual structured JSONs per receipt
│   ├── 0.json
│   ├── 1.json
│   └── ...          
├── summary.json          ← Aggregated financial metrics
└── report.html           ← Interactive HTML dashboard with visual analytics
```

### 📄 Sample JSON Output (Confidence-Scored)

```json
{
  "image": "X51005200931.jpg",
  "store_name": {
    "value": "WALMART SUPERCENTER",
    "confidence": 0.91,
    "flagged": false
  },
  "date": {
    "value": "2023-11-15",
    "confidence": 0.88,
    "flagged": false
  },
  "items": [
    { "name": "MILK 1GAL", "price": "3.99", "confidence": 0.82, "flagged": false }
  ],
  "total_amount": {
    "value": "47.23",
    "confidence": 0.95,
    "flagged": false
  },
  "overall_confidence": 0.89,
  "low_confidence_flags": [],
  "mean_ocr_confidence": 0.78,
  "ocr_engine": "tesseract"
}
```

## 🛠️ CLI Options

| Flag | Description | Default |
|------|-------------|---------|
| `--dataset PATH` | Directory containing source images | `AI-OCR dataset` |
| `--output PATH` | Destination for JSONs, summary, and reports | `outputs` |
| `--test N` | Limit processing to `N` images for rapid testing | All |
| `--image PATH` | Process a single image file directly | — |
| `--engine` | Force OCR engine: `auto`/`tesseract`/`easyocr` | `auto` |
| `--verbose` | Enable granular per-image debug logging | off |
| `--no-report` | Disable HTML dashboard generation | off |

## 📁 Repository Layout

- `src/preprocessor.py` — Dynamic image enhancement pipeline.
- `src/ocr_engine.py` — Engine wrapper & routing logic.
- `src/extractor.py` — Pattern matching and field-level heuristics.
- `src/confidence.py` — Multi-dimensional confidence scoring algorithms.
- `src/summarizer.py` & `src/report_generator.py` — Analytics & Visualization.
- `docs/documentation.md` — Detailed technical approach and methodology.
