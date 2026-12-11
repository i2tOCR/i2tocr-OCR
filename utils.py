"""Image validation, preprocessing and Tesseract integration."""

from __future__ import annotations

import io
import os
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


def ocr_core(
    image_bytes: bytes,
    lang: str = "fas",
    config_value: str = "--psm 6",
    timeout: int = 60,
) -> str:
    """Validate and recognize one image, returning Unicode text."""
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

        img_cv = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
        denoised = cv2.medianBlur(img_cv, 3)
        gray = cv2.cvtColor(denoised, cv2.COLOR_BGR2GRAY)
        binarised = cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            blockSize=11,
            C=2,
        )

        text = pytesseract.image_to_string(
            Image.fromarray(binarised),
            lang=lang,
            config=config_value,
            timeout=timeout,
        )
        return (text or "").strip()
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
