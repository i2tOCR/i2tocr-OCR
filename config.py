"""Environment-backed application settings."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Web hosts may start the process from a different working directory. Always
# resolve .env relative to this source file.
load_dotenv(Path(__file__).with_name(".env"))


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, default))
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer.") from exc
    if value < 1:
        raise RuntimeError(f"{name} must be positive.")
    return value


def _cors_origins_list() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "*").strip()
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return parts or ["*"]


CORS_ORIGINS = _cors_origins_list()
_env_creds = os.environ.get("CORS_ALLOW_CREDENTIALS", "").lower() in {"1", "true", "yes"}
CORS_ALLOW_CREDENTIALS = _env_creds and "*" not in CORS_ORIGINS

API_KEY = os.environ.get("API_KEY", "").strip()
MAX_FILE_MB = _positive_int("MAX_FILE_MB", 10)
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024
MAX_IMAGE_PIXELS = _positive_int("MAX_IMAGE_PIXELS", 25_000_000)
OCR_TIMEOUT_SECONDS = _positive_int("OCR_TIMEOUT_SECONDS", 60)
OCR_MAX_CONCURRENCY = _positive_int("OCR_MAX_CONCURRENCY", 1)

OCR_UPLOAD_TIMEOUT_SECONDS = _positive_int("OCR_UPLOAD_TIMEOUT_SECONDS", 15)
MULTIPART_OVERHEAD_BYTES = 64 * 1024
DEPLOY_COMMIT = os.environ.get("RENDER_GIT_COMMIT", os.environ.get("OCR_DEPLOY_COMMIT", ""))
