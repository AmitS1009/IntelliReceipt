#!/usr/bin/env bash
# =============================================================================
# setup.sh — One-shot environment setup for the Receipt OCR Pipeline
# =============================================================================
set -e

echo "============================================"
echo "  Receipt OCR Pipeline — Environment Setup  "
echo "============================================"

# ── 1. Check Python ─────────────────────────────────────────────────────────
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 is not installed. Please install Python 3.9+."
    exit 1
fi
PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "✓ Python $PY_VER found"

# ── 2. Check / Install Tesseract ─────────────────────────────────────────────
if ! command -v tesseract &>/dev/null; then
    echo "⚠  Tesseract not found. Attempting installation..."
    if command -v brew &>/dev/null; then
        brew install tesseract
    elif command -v apt-get &>/dev/null; then
        sudo apt-get update -q && sudo apt-get install -y tesseract-ocr
    else
        echo "ERROR: Cannot install Tesseract automatically."
        echo "  macOS:  brew install tesseract"
        echo "  Ubuntu: sudo apt-get install tesseract-ocr"
        exit 1
    fi
fi
echo "✓ Tesseract $(tesseract --version 2>&1 | head -1) found"

# ── 3. Create virtual environment ─────────────────────────────────────────────
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi
source venv/bin/activate

# ── 4. Install Python packages ────────────────────────────────────────────────
echo "Installing Python packages (this may take a few minutes)..."
pip install --upgrade pip -q
pip install -r requirements.txt -q

echo ""
echo "✓ Setup complete!"
echo ""
echo "To activate the environment:  source venv/bin/activate"
echo "To run the pipeline:          python3 run_pipeline.py"
echo "To test on 5 images:          python3 run_pipeline.py --test 5"
