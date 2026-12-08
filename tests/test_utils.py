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


def test_first_pass_retains_strokes_and_removes_large_margins(monkeypatch):
    from pathlib import Path
    import numpy as np
    import utils

    seen = []

    def recognize(page, **_kwargs):
        seen.append(page.size)
        pixels = np.asarray(page)
        assert page.width < 1280 and page.height < 720
        assert np.any(pixels == 0)
        assert np.all(pixels[:16] == 255)
        assert np.any((pixels > 0) & (pixels < 255))
        return " سلام "

    monkeypatch.setattr(utils.pytesseract, "image_to_string", recognize)
    image = Path(__file__).with_name("fixtures") / "persian.png"
    assert ocr_core(image.read_bytes()) == "سلام"
    assert len(seen) == 1


def test_second_pass_uses_remaining_time_budget(monkeypatch):
    from pathlib import Path
    import utils

    clock = iter([100.0, 102.0, 105.0])
    monkeypatch.setattr(utils, "time", type("Clock", (), {"monotonic": staticmethod(lambda: next(clock))}))
    attempts = []

    def recognize(_page, *, timeout, **_kwargs):
        attempts.append(timeout)
        return "" if len(attempts) == 1 else "سلام"

    monkeypatch.setattr(utils.pytesseract, "image_to_string", recognize)
    image = Path(__file__).with_name("fixtures") / "persian.png"
    assert ocr_core(image.read_bytes(), timeout=10) == "سلام"
    assert attempts == [8, 5]
