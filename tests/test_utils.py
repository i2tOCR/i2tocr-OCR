import pytest

from utils import OCRProcessingError, ocr_core


def test_invalid_image_has_safe_error():
    with pytest.raises(OCRProcessingError, match="Invalid, corrupted, or oversized image"):
        ocr_core(b"not-an-image")
