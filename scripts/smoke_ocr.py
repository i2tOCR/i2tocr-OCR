"""Exercise the same HTTP OCR endpoints used by the web and iOS clients."""

from __future__ import annotations

import argparse
import json
import os
import time
import unicodedata
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from uuid import uuid4

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def require(condition, message: str):
    if not condition:
        raise SystemExit(message)


def read_json(request: Request, timeout: float):
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def wait_for_ready(base: str, expected_commit: str, wait_seconds: int):
    deadline = time.monotonic() + wait_seconds
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            request = Request(f"{base}/ready", headers={"Cache-Control": "no-cache"})
            body = read_json(request, timeout=min(remaining, 15))
            if body.get("status") == "ok" and (not expected_commit or body.get("commit") == expected_commit):
                return
        except (URLError, OSError, ValueError):
            pass
        time.sleep(min(max(deadline - time.monotonic(), 0), 5))
    raise SystemExit(f"OCR readiness did not reach the expected revision at {base}.")


def scan(base: str, path: str, image: str, language: str, *, origin: str, api_key: str) -> str:
    boundary = uuid4().hex
    fields = {"lang": language, "config": "--psm 6"}
    body = bytearray()
    for key, value in fields.items():
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{image}"\r\n'
                'Content-Type: image/png\r\n\r\n'.encode())
    body.extend((FIXTURES / image).read_bytes())
    body.extend(f"\r\n--{boundary}--\r\n".encode())
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if origin:
        headers["Origin"] = origin
    if api_key:
        headers["X-API-Key"] = api_key
    with urlopen(Request(f"{base}{path}", data=body, headers=headers), timeout=90) as response:
        if origin:
            require(response.headers.get("Access-Control-Allow-Origin") in ("*", origin),
                    "The deployment did not allow the web client's origin.")
        payload = json.load(response)
    data = payload.get("data") or {}
    require(payload.get("status") == "success" and payload.get("detail") is None,
            f"OCR failed for {image} on {path}.")
    require(data.get("language") == language and data.get("config") == "--psm 6",
            f"Unexpected OCR metadata for {image} on {path}.")
    text = data.get("text")
    require(isinstance(text, str), f"OCR must return text for {image} on {path}.")
    return unicodedata.normalize("NFKC", text).translate(DIGITS).strip()


def deploy(hook_url: str, commit: str):
    parts = urlsplit(hook_url)
    require(parts.scheme == "https" and parts.hostname == "api.render.com" and parts.path.startswith("/deploy/"),
            "Expected a Render deploy-hook URL.")
    require(len(commit) == 40 and all(c in "0123456789abcdef" for c in commit), "Expected a full Git commit SHA.")
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "ref"]
    query.append(("ref", commit))
    url = urlunsplit(parts._replace(query=urlencode(query)))
    try:
        with urlopen(Request(url, method="POST"), timeout=25) as response:
            require(response.status in (200, 202), "Render refused to queue the deployment.")
    except (URLError, OSError) as exc:
        # The hook contains a secret, so never print the request or redirect URL.
        raise SystemExit(f"Render deploy request failed ({getattr(exc, 'code', type(exc).__name__)}).") from None
    print(f"Render accepted deployment for {commit}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--commit", default="")
    parser.add_argument("--origin", default="")
    parser.add_argument("--wait", type=int, default=120)
    parser.add_argument("--trigger-render", action="store_true")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    parts = urlsplit(base)
    require(parts.scheme == "https" or parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1"),
            "Use HTTPS for the deployed OCR service.")
    if args.trigger_render:
        deploy(os.environ["RENDER_DEPLOY_HOOK_URL"], args.commit)
    wait_for_ready(base, args.commit, args.wait)
    api_key = os.environ.get("OCR_API_KEY", "")
    for path in ("/ocr", "/ocr/sync"):
        persian = scan(base, path, "persian.png", "fas", origin=args.origin, api_key=api_key)
        require("سلام" in persian, f"Persian OCR regression on {path}: {persian!r}")
        mixed = scan(base, path, "mixed.png", "fas+eng", origin=args.origin, api_key=api_key)
        require("سلام" in mixed and "OCR" in mixed.upper() and "123" in mixed,
                f"Mixed OCR regression on {path}: {mixed!r}")
        blank = scan(base, path, "blank.png", "fas", origin=args.origin, api_key=api_key)
        require(not blank, f"Blank image returned OCR text on {path}: {blank!r}")
        print(f"{path}: Persian, mixed Persian/English, and blank-image checks passed.")


if __name__ == "__main__":
    main()
