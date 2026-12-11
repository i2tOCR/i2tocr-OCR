import asyncio
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

import main
from utils import OCRProcessingError


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main.config, "API_KEY", "")
    monkeypatch.setattr(main.config, "OCR_TIMEOUT_SECONDS", 60)
    monkeypatch.setattr(main.config, "OCR_MAX_CONCURRENCY", 1)
    monkeypatch.setattr(main, "installed_languages", lambda: {"fas", "eng", "chi_sim"})
    with TestClient(main.app) as active:
        yield active


@pytest.fixture(params=["/ocr", "/ocr/sync"])
def path(request):
    return request.param


def upload(client, path, *, content=b"image", fields=None, headers=None):
    return client.post(path, data=fields, headers=headers,
                       files={"file": ("scan.png", content, "image/png")})


def failure(response, status):
    assert response.status_code == status
    payload = response.json()
    assert payload["status"] == "failure"
    assert payload["data"] is None
    assert isinstance(payload["detail"], str)
    return payload["detail"]


def test_health_and_readiness(client, monkeypatch):
    monkeypatch.setattr(main.config, "DEPLOY_COMMIT", "test-commit")
    assert client.get("/").json()["status"] == "ok"
    assert client.get("/ready").json() == {"status": "ok", "commit": "test-commit"}
    monkeypatch.setattr(main.app.state, "languages", {"eng"})
    failure(client.get("/ready"), 503)


def test_default_request_and_unicode_contract(client, path, monkeypatch):
    text = "سلام دنیا؛ متن فارسی OCR 123"

    def fake_ocr(raw, lang, config_value, timeout):
        assert (raw, lang, config_value, timeout) == (b"image", "fas", "--psm 6", 60)
        return text

    monkeypatch.setattr(main, "ocr_core", fake_ocr)
    response = upload(client, path)
    assert response.status_code == 200
    assert response.json() == {
        "status": "success",
        "data": {"language": "fas", "config": "--psm 6", "text": text},
        "detail": None,
    }


@pytest.mark.parametrize("language", ["fas+eng", "chi_sim"])
def test_supported_explicit_languages(client, path, monkeypatch, language):
    monkeypatch.setattr(main, "ocr_core", lambda _raw, lang, psm, _timeout: f"{lang} {psm}")
    response = upload(client, path, fields={"lang": language, "config": "--psm  4"})
    assert response.status_code == 200
    assert response.json()["data"]["text"] == f"{language} --psm 4"


@pytest.mark.parametrize("fields", [{"lang": "zzz"}, {"lang": "fas+"}, {"config": "--psm 14"}, {"config": "--psm 6 --psm 4"}])
def test_invalid_options(client, path, fields):
    failure(upload(client, path, fields=fields), 400)


def test_missing_language_pack(client, path):
    failure(upload(client, path, fields={"lang": "deu"}), 503)


def test_empty_file_wrong_content_type_and_missing_field(client, path):
    failure(upload(client, path, content=b""), 400)
    failure(client.post(path, json={}), 415)
    failure(client.post(path, files={"other": ("a.png", b"x", "image/png")}), 422)


def test_authentication_uses_consistent_errors(client, path, monkeypatch):
    monkeypatch.setattr(main.config, "API_KEY", "local-test")
    monkeypatch.setattr(main, "ocr_core", lambda *_args: "سلام")
    failure(client.post(path, json={}), 401)
    failure(upload(client, path, headers={"X-API-Key": "wrong"}), 401)
    assert upload(client, path, headers={"X-API-Key": "local-test"}).status_code == 200


def test_file_and_request_limits(client, path, monkeypatch):
    monkeypatch.setattr(main.config, "MAX_FILE_BYTES", 8)
    failure(upload(client, path, content=b"123456789"), 413)
    monkeypatch.setattr(main, "ocr_core", lambda *_args: "سلام")
    assert upload(client, path, content=b"12345678").status_code == 200
    failure(upload(client, path, content=b"x", headers={"Content-Length": "100000"}), 413)


def test_streamed_request_limit_without_content_length(client, path, monkeypatch):
    monkeypatch.setattr(main.config, "MAX_FILE_BYTES", 4)
    monkeypatch.setattr(main.config, "MULTIPART_OVERHEAD_BYTES", 4)
    response = client.post(path, content=iter([b"12345", b"6789"]),
                           headers={"Content-Type": "multipart/form-data; boundary=example"})
    failure(response, 413)


@pytest.mark.parametrize("code", [422, 503, 504])
def test_engine_errors_are_reported(client, path, monkeypatch, code):
    def fail(*_args):
        raise OCRProcessingError("Engine error", code)

    monkeypatch.setattr(main, "ocr_core", fail)
    assert failure(upload(client, path), code) == "Engine error"


def test_preflight_has_cors_headers(client, path):
    response = client.options(path, headers={
        "Origin": "https://example.test", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "x-api-key",
    })
    expected_status = 200 if "*" in main.config.CORS_ORIGINS or "https://example.test" in main.config.CORS_ORIGINS else 400
    assert response.status_code == expected_status
    if expected_status == 200:
        assert "x-api-key" in response.headers["access-control-allow-headers"].lower()


def test_admission_rejects_parallel_ocr_and_recovers(client, monkeypatch):
    entered = threading.Event()
    release = threading.Event()

    def slow(*_args):
        entered.set()
        assert release.wait(5)
        return "سلام"

    monkeypatch.setattr(main, "ocr_core", slow)
    # Use one ASGI application instance so both clients share the admission limit.
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as api:
            first = asyncio.create_task(api.post("/ocr", files={"file": ("scan.png", b"image")}))
            try:
                assert await asyncio.to_thread(entered.wait, 5)
                second = await api.post("/ocr/sync", files={"file": ("scan.png", b"image")})
                failure(second, 429)
                assert second.headers["retry-after"] == "2"
            finally:
                release.set()
            assert (await first).status_code == 200
            assert (await api.post("/ocr/sync", files={"file": ("scan.png", b"image")})).status_code == 200

    asyncio.run(run())


def test_upload_timeout_cleans_up_slot(client, monkeypatch):
    monkeypatch.setattr(main.config, "OCR_UPLOAD_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(main, "ocr_core", lambda *_: "سلام")

    async def slow_body():
        yield b"--boundary\r\n"
        await asyncio.sleep(10)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as api:
            response = await api.post("/ocr", content=slow_body(), headers={
                "Content-Type": "multipart/form-data; boundary=boundary",
            })
            failure(response, 408)
            success = await api.post("/ocr", files={"file": ("scan.png", b"image")})
            assert success.status_code == 200

    asyncio.run(run())
