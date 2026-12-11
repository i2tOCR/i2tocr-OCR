"""Image validation, preprocessing and Tesseract integration."""

from __future__ import annotations

import io
import os
import time
import warnings

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageOps, UnidentifiedImageError

import config

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

if tesseract_cmd := os.environ.get("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

_MAX_DIM = 3000
Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS


class OCRProcessingError(RuntimeError):
    """A safe processing error that may be returned to an API client."""

    def __init__(self, detail: str, status_code: int = 422):
        super().__init__(detail)
        self.status_code = status_code


def installed_languages() -> set[str]:
    try:
        return set(pytesseract.get_languages(config=""))
    except (OSError, pytesseract.TesseractError):
        return set()


def _short_text_lines(gray: np.ndarray, foreground: np.ndarray) -> list[np.ndarray]:
    ink_rows = np.flatnonzero(np.any(foreground, axis=1))
    if not ink_rows.size:
        return []
    gap = max(12, min((int(ink_rows[-1]) - int(ink_rows[0]) + 1) // 8, 24))
    splits = np.flatnonzero(np.diff(ink_rows) > gap + 1) + 1
    bands = np.split(ink_rows, splits)
    if len(bands) > 4:
        return []

    lines = []
    for band in bands:
        top, bottom = int(band[0]), int(band[-1]) + 1
        if bottom - top < 8:
            continue
        x, _, width, _ = cv2.boundingRect(foreground[top:bottom])
        crop = gray[top:bottom, x:x + width]
        lines.append(cv2.copyMakeBorder(crop, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255))
    return lines


def ocr_core(
    image_bytes: bytes,
    lang: str = "fas",
    config_value: str = "--psm 6",
    timeout: int = 60,
) -> str:
    """Validate and recognize one image, returning Unicode text."""
    deadline = time.monotonic() + timeout

    def recognize(page: np.ndarray, options: str = config_value) -> str:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise OCRProcessingError("OCR processing timed out.", 504)
        text = pytesseract.image_to_string(
            Image.fromarray(page), lang=lang, config=options, timeout=remaining,
        )
        return (text or "").strip()

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(image_bytes)) as source:
                if source.width * source.height > config.MAX_IMAGE_PIXELS:
                    raise OCRProcessingError(
                        f"Image exceeds the {config.MAX_IMAGE_PIXELS:,}-pixel limit."
                    )
                source.load()
                img = ImageOps.exif_transpose(source).convert("RGB")

        if img.width > _MAX_DIM or img.height > _MAX_DIM:
            img.thumbnail((_MAX_DIM, _MAX_DIM), Image.Resampling.LANCZOS)

        gray = cv2.medianBlur(cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY), 3)
        low, high, _, _ = cv2.minMaxLoc(gray)
        if low == high:
            return ""

        # Keep the grayscale strokes intact for Tesseract's own thresholding.
        # The foreground mask locates the content and removes excess margins.
        _, foreground = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        x, y, width, height = cv2.boundingRect(foreground)
        if width and height:
            cropped = gray[y:y + height, x:x + width]
            page = cv2.copyMakeBorder(cropped, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255)
        else:
            page = gray
        text = recognize(page)
        if config_value == "--psm 6":
            lines = _short_text_lines(gray, foreground)
            recognized_count = sum(bool(line.strip()) for line in text.splitlines())
            if len(lines) > recognized_count:
                recovered = []
                for line in lines:
                    try:
                        value = recognize(line, "--dpi 180 --psm 13")
                    except OCRProcessingError as exc:
                        if text and exc.status_code == 504:
                            break
                        raise
                    if value:
                        recovered.append(value)
                if len(recovered) > recognized_count:
                    text = "\n".join(recovered)
        if text:
            return text

        # Keep adaptive thresholding as a fallback for unevenly lit images.
        binarised = cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            blockSize=11,
            C=2,
        )
        return recognize(binarised)
    except OCRProcessingError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise OCRProcessingError("Invalid, corrupted, or oversized image.") from exc
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRProcessingError("OCR engine is unavailable.", 503) from exc
    except pytesseract.TesseractError as exc:
        raise OCRProcessingError("Tesseract could not process this image or language.") from exc
    except RuntimeError as exc:
        if "timeout" in str(exc).lower():
            raise OCRProcessingError("OCR processing timed out.", 504) from exc
        raise OCRProcessingError("Image processing failed.") from exc
    except Exception as exc:
        raise OCRProcessingError("Image processing failed.") from exc
