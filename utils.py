"""
i2t OCR — OCR Core (utils.py)
==============================
Image preprocessing pipeline + Tesseract call.

Pipeline:
  1. Load image bytes with Pillow
  2. Resize if > 2000 px on any side (keeps aspect ratio)
  3. Convert to BGR for OpenCV
  4. Median blur  → noise removal
  5. Grayscale
  6. Adaptive threshold  → handle uneven lighting
  7. Pass binarised image to Tesseract
"""

import io
import os

import cv2
import numpy as np
import pytesseract
from PIL import Image

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

_tcmd = os.environ.get("TESSERACT_CMD")
if _tcmd:
    pytesseract.pytesseract.tesseract_cmd = _tcmd

# Maximum dimension in pixels before downscaling
_MAX_DIM = 2000


def ocr_core(image_bytes: bytes, lang: str = "eng", config: str = "--psm 4") -> str:
    """
    Run Tesseract OCR on raw image bytes.

    Args:
        image_bytes: Raw image data (any format Pillow can open).
        lang:        Tesseract language code(s), e.g. 'eng', 'eng+fas'.
        config:      Tesseract config string, e.g. '--psm 4'.

    Returns:
        Extracted text string, or an 'Error: …' string on failure.
    """
    try:
        # ── 1. Load ──────────────────────────────────────────────
        img = Image.open(io.BytesIO(image_bytes))
        if img.mode != "RGB":
            img = img.convert("RGB")

        # ── 2. Downscale if too large ─────────────────────────────
        if img.width > _MAX_DIM or img.height > _MAX_DIM:
            ratio = min(_MAX_DIM / img.width, _MAX_DIM / img.height)
            new_size = (int(img.width * ratio), int(img.height * ratio))
            img = img.resize(new_size, Image.Resampling.LANCZOS)

        # ── 3. Convert to OpenCV (BGR) ───────────────────────────
        img_cv = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)

        # ── 4. Denoise ────────────────────────────────────────────
        denoised = cv2.medianBlur(img_cv, 3)

        # ── 5. Grayscale ──────────────────────────────────────────
        gray = cv2.cvtColor(denoised, cv2.COLOR_BGR2GRAY)

        # ── 6. Adaptive threshold ─────────────────────────────────
        #    Handles documents with shadows or uneven illumination.
        binarised = cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            blockSize=11,
            C=2,
        )

        # ── 7. Tesseract ──────────────────────────────────────────
        final = Image.fromarray(binarised)
        text = pytesseract.image_to_string(final, lang=lang, config=config)
        return (text or "").strip()

    except pytesseract.TesseractNotFoundError:
        return "Error: Tesseract is not installed or not in PATH."
    except Exception as exc:
        msg = str(exc).lower()
        if "cannot identify image file" in msg:
            return f"Error: Invalid or corrupted image — {exc}"
        return f"Error: {exc}"