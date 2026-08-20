import main
from fastapi.testclient import TestClient


client = TestClient(main.app)


def test_health():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_persian_is_default_and_unicode_is_preserved(monkeypatch):
    expected = "سلام دنیا؛ این یک آزمون فارسی است."

    def fake_ocr(raw, lang, config_value, timeout):
        assert raw == b"image"
        assert lang == "fas"
        assert config_value == "--psm 6"
        assert timeout == 60
        return expected

    monkeypatch.setattr(main, "ocr_core", fake_ocr)
    response = client.post("/ocr/sync", files={"file": ("fa.jpg", b"image", "image/jpeg")})

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "success"
    assert payload["data"] == {
        "language": "fas",
        "config": "--psm 6",
        "text": expected,
    }


def test_mixed_persian_english_request(monkeypatch):
    monkeypatch.setattr(main, "ocr_core", lambda *args: "متن OCR 123")
    response = client.post(
        "/ocr",
        data={"lang": "fas+eng", "config": "--psm 4"},
        files={"file": ("mixed.png", b"image", "image/png")},
    )
    assert response.status_code == 200
    assert response.json()["data"]["language"] == "fas+eng"


def test_rejects_unsafe_tesseract_config():
    response = client.post(
        "/ocr/sync",
        data={"config": "--psm 6 -c debug_file=/tmp/output"},
        files={"file": ("fa.jpg", b"image", "image/jpeg")},
    )
    assert response.status_code == 400


def test_optional_api_key(monkeypatch):
    monkeypatch.setattr(main.config, "API_KEY", "test-secret")
    without_key = client.post("/ocr/sync", files={"file": ("fa.jpg", b"image")})
    assert without_key.status_code == 401

    monkeypatch.setattr(main, "ocr_core", lambda *args: "سلام")
    with_key = client.post(
        "/ocr/sync",
        headers={"X-API-Key": "test-secret"},
        files={"file": ("fa.jpg", b"image")},
    )
    assert with_key.status_code == 200
