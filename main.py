"""Single-service FastAPI backend for Persian-first OCR."""

from __future__ import annotations

import asyncio
import re
from typing import Optional

import config
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from utils import OCRProcessingError, ocr_core


class OCRData(BaseModel):
    language: str
    config: str
    text: str


class ServerResponse(BaseModel):
    status: str
    data: Optional[OCRData] = None
    detail: Optional[str] = None


app = FastAPI(
    title="i2t Persian OCR API",
    description="Single-service Persian-first OCR powered by Tesseract.",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=config.CORS_ALLOW_CREDENTIALS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)

_ocr_slots = asyncio.Semaphore(config.OCR_MAX_CONCURRENCY)
_LANG_RE = re.compile(r"[a-z]{3}(?:\+[a-z]{3})*")
_CONFIG_RE = re.compile(r"--psm\s+([0-9]|1[0-3])")
_SUPPORTED_LANGUAGES = {
    "ara", "chi_sim", "deu", "eng", "fas", "fra",
    "jpn", "por", "rus", "spa",
}


def _require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Protect public deployments when API_KEY is configured."""
    if config.API_KEY and x_api_key != config.API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key.",
        )


async def _read_limited(file: UploadFile) -> bytes:
    """Read an upload incrementally so the size limit also protects API memory."""
    data = bytearray()
    try:
        while chunk := await file.read(1024 * 1024):
            data.extend(chunk)
            if len(data) > config.MAX_FILE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"File exceeds the {config.MAX_FILE_MB} MB limit.",
                )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Could not read uploaded file.") from exc
    finally:
        await file.close()

    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    return bytes(data)


def _clean_lang(lang: str) -> str:
    lang = lang.strip().lower()
    if not _LANG_RE.fullmatch(lang):
        raise HTTPException(status_code=400, detail="Invalid language. Use 'fas' or 'fas+eng'.")
    missing = set(lang.split("+")) - _SUPPORTED_LANGUAGES
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Language pack is not installed: {', '.join(sorted(missing))}.",
        )
    return lang


def _clean_config(value: str) -> str:
    value = value.strip()
    match = _CONFIG_RE.fullmatch(value)
    if not match:
        raise HTTPException(status_code=400, detail="Config must be exactly '--psm N' (N: 0-13).")
    return f"--psm {match.group(1)}"


async def _perform_ocr(raw: bytes, lang: str, tesseract_config: str) -> ServerResponse:
    try:
        async with _ocr_slots:
            text = await asyncio.to_thread(
                ocr_core,
                raw,
                lang,
                tesseract_config,
                config.OCR_TIMEOUT_SECONDS,
            )
    except OCRProcessingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return ServerResponse(
        status="success",
        data=OCRData(language=lang, config=tesseract_config, text=text),
    )


@app.get("/", tags=["Health"])
def health():
    return {"status": "ok", "service": "i2t Persian OCR API", "version": "3.0.0"}


@app.post("/ocr", response_model=ServerResponse, tags=["OCR"])
@app.post("/ocr/sync", response_model=ServerResponse, tags=["OCR"])
async def recognize(
    file: UploadFile = File(...),
    lang: str = Form("fas"),
    config_value: str = Form("--psm 6", alias="config"),
    _: None = Depends(_require_api_key),
):
    """Recognize an image directly; `fas` is the default language."""
    clean_lang = _clean_lang(lang)
    clean_config = _clean_config(config_value)
    raw = await _read_limited(file)
    return await _perform_ocr(raw, clean_lang, clean_config)
