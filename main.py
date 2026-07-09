"""
i2t OCR — FastAPI Backend
=========================
Two OCR endpoints:
  POST /ocr        → async (queues Celery task, returns task_id)
  POST /ocr/sync   → sync-style (polls internally, returns result directly)
  GET  /ocr/{id}   → poll task status

Both ultimately use Tesseract under the hood (server-side).
The difference from the browser Tesseract.js:
  - Server processes higher quality with image pre-processing (OpenCV)
  - Supports more PSM modes and language combos
"""

import asyncio
import base64
import re

import config  # noqa: F401  — load .env before importing Celery app

from celery import states
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

from tasks import celery_app, ocr_task


# ─────────────────────────────────────────────────
# Pydantic Models
# ─────────────────────────────────────────────────

class OCRData(BaseModel):
    language: str
    config: str
    text: str


class ServerResponse(BaseModel):
    """
    Unified response for all OCR endpoints.

    status values:
        queued     → Celery task created, not started yet
        processing → task running (async / timed-out sync)
        success    → result ready
        failure    → task crashed
    """
    status: str
    data: Optional[OCRData] = None
    detail: Optional[str] = None
    task_id: Optional[str] = None


# ─────────────────────────────────────────────────
# App
# ─────────────────────────────────────────────────

app = FastAPI(
    title="i2t OCR API",
    description="Server-side Tesseract OCR with async Celery queue.",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=config.CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────
# Validation helpers
# ─────────────────────────────────────────────────

MAX_FILE_MB = 10


def _check_size(data: bytes) -> None:
    mb = len(data) / (1024 * 1024)
    if mb > MAX_FILE_MB:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File too large ({mb:.1f} MB). Limit is {MAX_FILE_MB} MB.",
        )


def _clean_lang(lang: str) -> str:
    """Allow letters and '+' only — e.g. 'eng', 'eng+fas'."""
    lang = lang.strip()
    if not re.fullmatch(r"[a-zA-Z+]+", lang):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid language code. Use ISO codes like 'eng', 'fas', 'eng+deu'.",
        )
    return lang


def _clean_config(config: str) -> str:
    """Block shell injection; require --psm prefix."""
    config = config.strip()
    for bad in (";", "|", "&", "`", "$"):
        if bad in config:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Forbidden character '{bad}' in config.",
            )
    if not config.startswith("--psm"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Config must start with '--psm'.",
        )
    return config


def _timeout_for(data: bytes) -> float:
    """Adaptive timeout: 10 s base + 5 s per MB, capped at 60 s."""
    mb = len(data) / (1024 * 1024)
    return min(10.0 + 5.0 * mb, 60.0)


def _encode(data: bytes) -> str:
    return base64.b64encode(data).decode()


# ─────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────

@app.get("/", tags=["Health"])
def health():
    return {"status": "ok", "service": "i2t OCR API"}


# ── Async endpoint ──────────────────────────────

@app.post(
    "/ocr",
    response_model=ServerResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["OCR"],
    summary="Queue OCR task (async)",
)
async def ocr_async(
    file: UploadFile = File(...),
    lang: str = Form("eng"),
    config: str = Form("--psm 4"),
):
    """
    Returns immediately with a `task_id`.
    Poll `GET /ocr/{task_id}` for the result.
    """
    raw = await _read(file)
    _check_size(raw)
    lang = _clean_lang(lang)
    config = _clean_config(config)

    task = ocr_task.delay(_encode(raw), lang, config)

    return ServerResponse(
        status="queued",
        task_id=task.id,
        detail="Poll GET /ocr/{task_id} for the result.",
    )


# ── Poll endpoint ───────────────────────────────

@app.get(
    "/ocr/{task_id}",
    response_model=ServerResponse,
    tags=["OCR"],
    summary="Poll task result",
)
async def ocr_poll(task_id: str):
    result = celery_app.AsyncResult(task_id)

    if result.state in (states.PENDING, states.STARTED, states.RETRY, states.RECEIVED):
        return ServerResponse(
            status="processing",
            task_id=task_id,
            detail=f"Task is {result.state.lower()}.",
        )

    if result.state == states.SUCCESS:
        r = result.result or {}
        return ServerResponse(
            status="success",
            task_id=task_id,
            data=OCRData(
                language=r.get("language", "unknown"),
                config=r.get("config", ""),
                text=r.get("text", ""),
            ),
        )

    if result.state == states.FAILURE:
        return ServerResponse(
            status="failure",
            task_id=task_id,
            detail=str(result.info),
        )

    return ServerResponse(
        status="failure",
        task_id=task_id,
        detail=f"Unexpected state: {result.state}",
    )


# ── Sync endpoint (primary for web client) ──────

@app.post(
    "/ocr/sync",
    response_model=ServerResponse,
    tags=["OCR"],
    summary="Synchronous OCR (recommended for web client)",
)
async def ocr_sync(
    file: UploadFile = File(...),
    lang: str = Form("eng"),
    config: str = Form("--psm 4"),
):
    """
    Blocks until the task finishes OR adaptive timeout is reached.
    On timeout: returns task_id so the client can continue polling.

    This is the preferred endpoint for the web client because it gives
    a direct result without the client needing to manage polling.
    """
    raw = await _read(file)
    _check_size(raw)
    lang = _clean_lang(lang)
    config = _clean_config(config)

    task = ocr_task.delay(_encode(raw), lang, config)
    timeout = _timeout_for(raw)
    poll_interval = 0.4
    elapsed = 0.0

    while elapsed < timeout:
        result = celery_app.AsyncResult(task.id)

        if result.state == states.SUCCESS:
            r = result.result or {}
            result.forget()          # clean up Redis
            return ServerResponse(
                status="success",
                data=OCRData(
                    language=r.get("language", "unknown"),
                    config=r.get("config", ""),
                    text=r.get("text", ""),
                ),
            )

        if result.state == states.FAILURE:
            return ServerResponse(
                status="failure",
                task_id=task.id,
                detail=str(result.info),
            )

        await asyncio.sleep(poll_interval)
        elapsed += poll_interval

    # Timeout — client continues polling
    return ServerResponse(
        status="processing",
        task_id=task.id,
        detail=f"Still processing after {timeout:.0f}s. Poll GET /ocr/{task.id}.",
    )


# ─────────────────────────────────────────────────
# Internal helper
# ─────────────────────────────────────────────────

async def _read(file: UploadFile) -> bytes:
    try:
        return await file.read()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not read file: {exc}")