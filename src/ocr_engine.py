"""
ocr_engine.py
=============
OCR engine wrapper for the Receipt OCR Pipeline.

Primary engine:  Tesseract OCR (pytesseract)
Fallback engine: EasyOCR  (activated when Tesseract confidence < threshold)

Returns structured result:
{
    "text":              str,           # full extracted text
    "lines":             list[str],     # text split by lines
    "word_data":         list[dict],    # per-word {text, conf, left, top, width, height}
    "mean_confidence":   float,         # 0.0 – 1.0
    "engine":            str            # "tesseract" | "easyocr"
}
"""

import re
import numpy as np

# ── Optional imports (graceful degradation) ───────────────────────────────────
try:
    import pytesseract
    from pytesseract import Output
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False

try:
    import easyocr
    EASYOCR_AVAILABLE = True
    _easyocr_reader = None  # Lazy initialise (heavy model load)
except ImportError:
    EASYOCR_AVAILABLE = False


# ── Constants ─────────────────────────────────────────────────────────────────
TESSERACT_CONFIG = "--psm 4 --oem 3"   # Single-column page, LSTM engine
TESSERACT_FALLBACK_CONFIG = "--psm 6 --oem 3"  # Uniform block of text
EASYOCR_FALLBACK_THRESHOLD = 40        # Tesseract mean conf < this → use EasyOCR
MIN_WORD_CONF = 0                      # Filter tesseract noise (conf == -1 means non-word)


def _get_easyocr_reader():
    """Lazily initialise EasyOCR reader (avoids slow GPU model load at import)."""
    global _easyocr_reader
    if _easyocr_reader is None:
        if not EASYOCR_AVAILABLE:
            raise RuntimeError("EasyOCR is not installed. Run: pip install easyocr")
        _easyocr_reader = easyocr.Reader(["en"], gpu=False, verbose=False)
    return _easyocr_reader


def _tesseract_ocr(image: np.ndarray) -> dict:
    """
    Run Tesseract OCR on a preprocessed image.

    Args:
        image: Grayscale numpy array (preprocessed).

    Returns:
        OCR result dict.
    """
    if not TESSERACT_AVAILABLE:
        raise RuntimeError("pytesseract is not installed. Run: pip install pytesseract")

    # Attempt primary config
    try:
        data = pytesseract.image_to_data(
            image,
            config=TESSERACT_CONFIG,
            output_type=Output.DICT
        )
    except Exception:
        # Fallback config
        data = pytesseract.image_to_data(
            image,
            config=TESSERACT_FALLBACK_CONFIG,
            output_type=Output.DICT
        )

    # Filter valid words
    word_data = []
    confidences = []
    for i, conf in enumerate(data["conf"]):
        try:
            conf_val = int(conf)
        except (ValueError, TypeError):
            continue
        if conf_val < MIN_WORD_CONF:
            continue
        text = str(data["text"][i]).strip()
        if not text:
            continue
        word_data.append({
            "text": text,
            "conf": conf_val,
            "left": data["left"][i],
            "top": data["top"][i],
            "width": data["width"][i],
            "height": data["height"][i],
        })
        if conf_val >= 0:
            confidences.append(conf_val)

    full_text = pytesseract.image_to_string(image, config=TESSERACT_CONFIG)
    mean_conf = float(np.mean(confidences)) if confidences else 0.0

    return {
        "text": full_text,
        "lines": [l for l in full_text.splitlines() if l.strip()],
        "word_data": word_data,
        "mean_confidence": mean_conf / 100.0,   # normalise to 0–1
        "engine": "tesseract",
    }


def _easyocr_ocr(image: np.ndarray) -> dict:
    """
    Run EasyOCR on a preprocessed image.

    Args:
        image: Grayscale numpy array.

    Returns:
        OCR result dict.
    """
    reader = _get_easyocr_reader()
    results = reader.readtext(image, detail=1, paragraph=False)

    word_data = []
    confidences = []
    lines_text = []

    for (bbox, text, prob) in results:
        text = text.strip()
        if not text:
            continue
        # bbox is [[x1,y1],[x2,y1],[x2,y2],[x1,y2]]
        xs = [p[0] for p in bbox]
        ys = [p[1] for p in bbox]
        word_data.append({
            "text": text,
            "conf": int(prob * 100),
            "left": int(min(xs)),
            "top": int(min(ys)),
            "width": int(max(xs) - min(xs)),
            "height": int(max(ys) - min(ys)),
        })
        confidences.append(prob)
        lines_text.append(text)

    full_text = "\n".join(lines_text)
    mean_conf = float(np.mean(confidences)) if confidences else 0.0

    return {
        "text": full_text,
        "lines": lines_text,
        "word_data": word_data,
        "mean_confidence": mean_conf,   # already 0–1
        "engine": "easyocr",
    }


def run_ocr(image: np.ndarray, force_engine: str = "auto") -> dict:
    """
    Run OCR on a preprocessed image with optional engine selection.

    Strategy:
        1. Try Tesseract (fast, good for clean receipts).
        2. If mean_confidence < EASYOCR_FALLBACK_THRESHOLD, retry with EasyOCR.

    Args:
        image:        Preprocessed grayscale numpy array.
        force_engine: "tesseract" | "easyocr" | "auto" (default)

    Returns:
        OCR result dict with keys: text, lines, word_data, mean_confidence, engine
    """
    if force_engine == "easyocr":
        return _easyocr_ocr(image)

    if force_engine == "tesseract" or not EASYOCR_AVAILABLE:
        return _tesseract_ocr(image)

    # AUTO mode
    if TESSERACT_AVAILABLE:
        tess_result = _tesseract_ocr(image)
        # Use EasyOCR fallback only if Tesseract is unreliable
        if tess_result["mean_confidence"] * 100 < EASYOCR_FALLBACK_THRESHOLD:
            try:
                easy_result = _easyocr_ocr(image)
                # Pick the one with higher confidence
                if easy_result["mean_confidence"] > tess_result["mean_confidence"]:
                    easy_result["fallback_reason"] = (
                        f"Tesseract confidence {tess_result['mean_confidence']:.2f} "
                        f"< threshold {EASYOCR_FALLBACK_THRESHOLD/100:.2f}"
                    )
                    return easy_result
            except Exception:
                pass  # EasyOCR failed, stick with Tesseract
        return tess_result

    # Only EasyOCR available
    return _easyocr_ocr(image)


def extract_text_only(image: np.ndarray) -> str:
    """Convenience wrapper — returns raw text string."""
    return run_ocr(image)["text"]
