"""
preprocessor.py
===============
Image preprocessing module for the Receipt OCR Pipeline.

Handles:
  - Grayscale conversion
  - CLAHE contrast enhancement
  - Denoising (Gaussian + Non-local Means)
  - Skew / rotation correction via Hough line transform
  - Adaptive thresholding (binarisation)
  - Upscaling low-resolution images

Usage:
    from src.preprocessor import preprocess_image
    processed = preprocess_image("path/to/receipt.jpg")
"""

import cv2
import numpy as np
from pathlib import Path


# ── Constants ──────────────────────────────────────────────────────────────────
MIN_WIDTH = 800          # Upscale images narrower than this
CLAHE_CLIP = 2.5         # CLAHE clip limit
CLAHE_TILE = (8, 8)      # CLAHE tile grid size
DESKEW_ANGLE_THRESH = 45 # Ignore corrections beyond ±45°


def load_image(image_path: str) -> np.ndarray:
    """Load image from disk, handling Unicode paths safely."""
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")
    img = cv2.imdecode(
        np.fromfile(str(path), dtype=np.uint8),
        cv2.IMREAD_COLOR
    )
    if img is None:
        raise ValueError(f"Failed to decode image: {image_path}")
    return img


def to_grayscale(img: np.ndarray) -> np.ndarray:
    """Convert BGR image to grayscale."""
    if len(img.shape) == 2:
        return img  # already grayscale
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def upscale_if_small(img: np.ndarray, min_width: int = MIN_WIDTH) -> np.ndarray:
    """
    Upscale small images using INTER_CUBIC for better OCR accuracy.
    Receipts narrower than min_width pixels are doubled in size.
    """
    h, w = img.shape[:2]
    if w < min_width:
        scale = min_width / w
        new_w = int(w * scale)
        new_h = int(h * scale)
        img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
    return img


def enhance_contrast(gray: np.ndarray) -> np.ndarray:
    """Apply CLAHE (Contrast Limited Adaptive Histogram Equalization)."""
    clahe = cv2.createCLAHE(clipLimit=CLAHE_CLIP, tileGridSize=CLAHE_TILE)
    return clahe.apply(gray)


def denoise(gray: np.ndarray) -> np.ndarray:
    """
    Two-stage denoising:
      1. Gaussian blur to smooth mild noise
      2. Non-local Means for stronger denoising if image is noisy
    """
    # Estimate noise level via Laplacian variance
    lap_var = cv2.Laplacian(gray, cv2.CV_64F).var()

    if lap_var < 50:
        # Very noisy image — apply stronger Non-local Means
        denoised = cv2.fastNlMeansDenoising(gray, h=15, templateWindowSize=7, searchWindowSize=21)
    elif lap_var < 200:
        # Moderately noisy — gentle Gaussian
        denoised = cv2.GaussianBlur(gray, (3, 3), 0)
    else:
        # Clean image — skip denoising to preserve text sharpness
        denoised = gray

    return denoised


def get_skew_angle(gray: np.ndarray) -> float:
    """
    Estimate document skew angle using Hough line transform.
    Returns angle in degrees (positive = clockwise tilt).
    """
    # Edge detection
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)

    # Hough lines — detect prominent lines
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180,
        threshold=80,
        minLineLength=gray.shape[1] // 4,
        maxLineGap=20
    )

    if lines is None or len(lines) == 0:
        return 0.0

    angles = []
    for line in lines:
        x1, y1, x2, y2 = line[0]
        if x2 - x1 == 0:
            continue
        angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        # Only keep near-horizontal lines (receipt text lines)
        if abs(angle) < DESKEW_ANGLE_THRESH:
            angles.append(angle)

    if not angles:
        return 0.0

    # Use median to be robust against outliers
    return float(np.median(angles))


def deskew(gray: np.ndarray) -> np.ndarray:
    """Correct document skew by rotating the image."""
    angle = get_skew_angle(gray)
    if abs(angle) < 0.5:  # Skip tiny corrections
        return gray

    h, w = gray.shape
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        gray, M, (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE
    )
    return rotated


def binarize(gray: np.ndarray) -> np.ndarray:
    """
    Adaptive binarisation using a blend of Otsu's threshold and
    adaptive Gaussian thresholding for uneven lighting.
    """
    # Otsu's global threshold
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # Adaptive threshold for local lighting variations
    adaptive = cv2.adaptiveThreshold(
        gray, 255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        blockSize=31,
        C=10
    )

    # Combine: take union (both methods agree it's foreground → keep)
    combined = cv2.bitwise_and(otsu, adaptive)
    return combined


def preprocess_image(image_path: str, return_intermediate: bool = False) -> np.ndarray:
    """
    Full preprocessing pipeline for a receipt image.

    Steps:
        1. Load & upscale
        2. Grayscale
        3. Contrast enhancement (CLAHE)
        4. Denoising
        5. Deskewing
        6. Binarisation

    Args:
        image_path: Path to the input image.
        return_intermediate: If True, return dict with each stage result.

    Returns:
        Preprocessed grayscale binary image (numpy array).
    """
    img = load_image(image_path)
    img = upscale_if_small(img)
    gray = to_grayscale(img)

    intermediate = {"original_gray": gray.copy()} if return_intermediate else {}

    gray = enhance_contrast(gray)
    if return_intermediate:
        intermediate["contrast_enhanced"] = gray.copy()

    gray = denoise(gray)
    if return_intermediate:
        intermediate["denoised"] = gray.copy()

    gray = deskew(gray)
    if return_intermediate:
        intermediate["deskewed"] = gray.copy()

    result = binarize(gray)
    if return_intermediate:
        intermediate["binarized"] = result.copy()
        return result, intermediate

    return result


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        out = preprocess_image(sys.argv[1])
        cv2.imwrite("preprocessed_test.jpg", out)
        print(f"Saved preprocessed image: preprocessed_test.jpg  (shape={out.shape})")
