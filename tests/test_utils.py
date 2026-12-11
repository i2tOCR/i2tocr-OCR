import pytest

from utils import OCRProcessingError, ocr_core


def test_invalid_image_has_safe_error():
    with pytest.raises(OCRProcessingError, match="Invalid, corrupted, or oversized image"):
        ocr_core(b"not-an-image")


def test_discovery_handles_unavailable_tesseract(monkeypatch):
    import utils

    def unavailable(**_kwargs):
        raise utils.pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(utils.pytesseract, "get_languages", unavailable)
    assert utils.installed_languages() == set()


@pytest.mark.parametrize("error_type, status", [("timeout", 504), ("unavailable", 503)])
def test_engine_statuses_use_distinct_http_errors(monkeypatch, error_type, status):
    from pathlib import Path
    import utils

    def fail(*_args, **_kwargs):
        if error_type == "timeout":
            raise RuntimeError("Tesseract process timeout")
        raise utils.pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(utils.pytesseract, "image_to_string", fail)
    image = Path(__file__).with_name("fixtures") / "persian.png"
    with pytest.raises(OCRProcessingError) as caught:
        ocr_core(image.read_bytes())
    assert caught.value.status_code == status
