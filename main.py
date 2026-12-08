"""Single-service FastAPI backend for Persian-first OCR."""

from __future__ import annotations

import asyncio
import re
from contextlib import asynccontextmanager

import config
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import APIKeyHeader
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from request_limits import OCRRequestLimits, error_response
from utils import OCRProcessingError, installed_languages, ocr_core


class OCRData(BaseModel):
    language: str
    config: str
    text: str


class ServerResponse(BaseModel):
    status: str
    data: OCRData | None = None
    detail: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.languages = await asyncio.to_thread(installed_languages)
    yield


app = FastAPI(title="i2t Persian OCR API", version="3.0.0", lifespan=lifespan)
app.add_middleware(OCRRequestLimits)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=config.CORS_ALLOW_CREDENTIALS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)

_api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
_CONFIG_RE = re.compile(r"--psm\s+([0-9]|1[0-3])")
_SUPPORTED_LANGUAGES = {
    "ara", "chi_sim", "deu", "eng", "fas", "fra", "jpn", "por", "rus", "spa",
}


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(_request: Request, error: StarletteHTTPException):
    return error_response(error.status_code, str(error.detail), error.headers)


@app.exception_handler(RequestValidationError)
async def handle_invalid_request(_request: Request, _error: RequestValidationError):
    return error_response(422, "Provide one image in the 'file' field and valid OCR options.")


def _clean_lang(lang: str) -> str:
    choices = lang.strip().lower().split("+")
    if not all(choice in _SUPPORTED_LANGUAGES for choice in choices):
        raise HTTPException(400, "Unsupported OCR language. Use supported codes such as 'fas' or 'fas+eng'.")
    return "+".join(choices)


def _clean_config(value: str) -> str:
    match = _CONFIG_RE.fullmatch(value.strip())
    if not match:
        raise HTTPException(400, "Config must be exactly '--psm N' (N: 0-13).")
    return f"--psm {match.group(1)}"


@app.get("/", tags=["Health"])
def health():
    return {"status": "ok", "service": "i2t Persian OCR API", "version": app.version}


@app.get("/ready", tags=["Health"])
def ready(request: Request):
    if not {"fas", "eng"}.issubset(request.app.state.languages):
        return error_response(503, "The OCR engine or required language packs are unavailable.")
    return {"status": "ok", "commit": config.DEPLOY_COMMIT}


@app.post("/ocr", response_model=ServerResponse, tags=["OCR"], dependencies=[Depends(_api_key)])
@app.post("/ocr/sync", response_model=ServerResponse, tags=["OCR"], dependencies=[Depends(_api_key)])
async def recognize(
    request: Request,
    file: UploadFile = File(...),
    lang: str = Form("fas"),
    config_value: str = Form("--psm 6", alias="config"),
):
    clean_lang = _clean_lang(lang)
    clean_config = _clean_config(config_value)
    if not set(clean_lang.split("+")).issubset(request.app.state.languages):
        raise HTTPException(503, "The requested OCR language packs are unavailable.")
    try:
        raw = await file.read(config.MAX_FILE_BYTES + 1)
    finally:
        await file.close()
    if len(raw) > config.MAX_FILE_BYTES:
        raise HTTPException(413, f"File exceeds the {config.MAX_FILE_MB} MB limit.")
    if not raw:
        raise HTTPException(400, "Uploaded file is empty.")

    try:
        text = await asyncio.to_thread(ocr_core, raw, clean_lang, clean_config, config.OCR_TIMEOUT_SECONDS)
    except OCRProcessingError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return ServerResponse(status="success", data=OCRData(language=clean_lang, config=clean_config, text=text))
