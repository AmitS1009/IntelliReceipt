# Technical Documentation: Receipt OCR Pipeline

## 1. Executive Summary

This project implements a highly robust, fault-tolerant AI pipeline designed to extract structured financial data from a wildly diverse set of real-world receipt images. The core engineering philosophy behind this system is **Confidence-Aware Extraction**. Rather than blindly trusting OCR outputs, the system treats text extraction as a probabilistic process—scoring every field based on visual clarity, pattern validation, and contextual heuristics, ultimately yielding reliable, enterprise-ready JSON data.

---

## 2. Architectural Approach & Methodology

The pipeline operates in four decoupled stages, ensuring modularity and testability.

### Stage 1: Adaptive Image Preprocessing (`src/preprocessor.py`)
Real-world receipts suffer from variable lighting, crinkles, and camera sensor noise. The preprocessing pipeline applies transformations dynamically:
- **Upscaling**: Low-resolution images (< 800px width) are upscaled via `INTER_CUBIC` interpolation to improve character definition.
- **Contrast Normalization**: CLAHE (Contrast Limited Adaptive Histogram Equalization) is applied to recover text from faded thermal paper or shadows.
- **Adaptive Denoising**: The system computes the image's Laplacian variance to estimate noise. Clean images bypass heavy filtering to retain edge sharpness, while noisy images undergo Non-Local Means (NLM) denoising.
- **Skew Correction**: Uses Canny edge detection and the Hough Line Transform to calculate the median text angle, rotating the image to correct tilts up to ±45°.
- **Binarization**: Merges Otsu's global thresholding with Adaptive Gaussian thresholding to handle localized lighting gradients effectively.

### Stage 2: Dual-Engine OCR (`src/ocr_engine.py`)
No single OCR engine is perfect for all scenarios. This system implements a routing strategy:
- **Primary**: Tesseract 5.x (`--psm 4` for single-column variable text). Highly performant for clean, standard receipts.
- **Fallback**: EasyOCR (Deep Learning-based). Automatically triggered if Tesseract's mean word confidence drops below 40%, ensuring recovery on heavily degraded or highly stylized fonts.

### Stage 3: Intelligent Field Extraction (`src/extractor.py`)
Raw OCR text is noisy. The extractor relies on robust heuristics rather than fragile regex matching alone:
- **Price Disambiguation**: Uses strict regex requiring decimal points (or currency symbols) to prevent barcodes, ZIP codes, and store IDs from being interpreted as prices.
- **Total Amount Logic**: Scans for prioritized keywords (`GRAND TOTAL` > `AMOUNT DUE` > `TOTAL`). If a match is found, it traverses the line horizontally to capture the corresponding price. Fallback logic caps realistic totals to prevent anomalies.
- **Store Name Identification**: Cross-references the first 8 lines against a dictionary of 60+ known national vendors. If absent, it evaluates the top lines using an alphabetic-density ratio to bypass store addresses and phone numbers.
- **Itemization**: Uses regex line-pairing (`Item Description` <2+ spaces> `Price`), actively filtering out noise lines (e.g., "TAX", "SUBTOTAL", "VISA").

### Stage 4: Multi-Dimensional Confidence Scoring (`src/confidence.py`)
This is the critical layer for downstream data reliability. Scores are calculated on a `0.0` to `1.0` scale.
- **Store Name**: 40% OCR word confidence + 30% heuristic matched strength + 30% format validation.
- **Date**: 35% OCR confidence + 65% regex pattern strictness (e.g., ISO dates score 1.0).
- **Total Amount**: 25% OCR confidence + 40% keyword proximity + 35% currency format validation.
- **Flagging System**: Any field scoring below `0.70` is appended to the `low_confidence_flags` array, signaling the need for human-in-the-loop (HITL) review in a production environment.

---

## 3. Engineering Challenges & Solutions

### Challenge 1: Barcodes and IDs misinterpreted as Financial Data
**Issue**: Long numerical strings like `00000158` or `1789` were frequently extracted as `$158.00` or `$1789.00`.
**Solution**: Implemented `_is_barcode_or_id_line()`, which rejects lines with >70% digit density. Furthermore, the `PRICE_RE` regex was strictly updated to require a decimal point `.` unless explicitly prefixed by a currency symbol.

### Challenge 2: Unpredictable Store Layouts
**Issue**: Grocery stores use narrow single columns, while restaurants use multi-column item/price layouts.
**Solution**: Configured Tesseract with Page Segmentation Mode 4 (`--psm 4`), which assumes a single column of text of variable sizes, yielding the highest accuracy across mixed formats.

### Challenge 3: Pipeline Brittleness
**Issue**: A single corrupted, 0-byte, or completely illegible image could halt a batch job of thousands of receipts.
**Solution**: Designed `pipeline.py` with strict exception boundaries. Failures generate an explicit error JSON containing `confidence: 0.0` and the traceback, allowing the batch process to complete 100% of the time.

---

## 4. Roadmap & Future Enhancements

If this project were to be expanded into a larger enterprise application, the following iterations would be prioritized:

1. **LLM Post-Processing (Semantic Extraction)**
   Instead of heuristic regex, pipe the raw OCR text into a small, cost-effective LLM (e.g., Llama-3-8B or GPT-4o-mini) with a structured JSON schema prompt. This would drastically improve accuracy on highly unstructured or exotic receipt layouts.
   
2. **Vision-Language Models (VLM) for End-to-End Extraction**
   Fine-tune models like Donut or LayoutLMv3 on a proprietary receipt dataset. These models operate directly on the pixels to produce JSON, bypassing the need for explicit OCR and text-parsing steps entirely.

3. **Geometric Table Detection**
   Utilize OpenCV contour detection or models like TableNet to physically crop the itemized list area before passing it to the OCR engine, dramatically reducing noise from headers, footers, and marketing text.

4. **Continuous Learning Loop**
   Build an API endpoint where human reviewers correct flagged fields (confidence < 0.70). These corrections would automatically populate a test suite to prevent regressions and fine-tune future OCR models.
