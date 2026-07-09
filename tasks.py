"""
i2t OCR — Celery Tasks
======================
Celery worker that runs the actual Tesseract OCR.
Broker + backend: Redis (configured via environment variables).
"""

import config  # noqa: F401  — load .env before Celery reads broker URLs

import base64
import io

from celery import Celery
from PIL import Image

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass  # HEIF support is optional

from utils import ocr_core


# ─────────────────────────────────────────────────
# Celery app
# ─────────────────────────────────────────────────

celery_app = Celery(
    "tasks",
    broker=config.CELERY_BROKER_URL,
    backend=config.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    worker_prefetch_multiplier=1,   # one task at a time per worker process
    task_acks_late=True,            # ack after completion, not on receive
    result_expires=3600,            # results live 1 hour in Redis
)


# ─────────────────────────────────────────────────
# OCR Task
# ─────────────────────────────────────────────────

@celery_app.task(name="ocr_task", bind=True, max_retries=0)
def ocr_task(self, image_base64: str, lang: str, config: str) -> dict:
    """
    Celery task: decode base64 image → normalise to PNG → run OCR.

    Returns:
        {"language": str, "config": str, "text": str}

    Raises:
        RuntimeError on any processing failure (propagates to Celery FAILURE state).
    """
    # 1. Decode
    raw_bytes = base64.b64decode(image_base64)

    # 2. Normalise to PNG via Pillow
    #    (handles JPEG, WebP, HEIF, BMP, TIFF, GIF …)
    img = Image.open(io.BytesIO(raw_bytes))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    # 3. Run OCR
    text = ocr_core(png_bytes, lang=lang, config=config)

    if isinstance(text, str) and text.startswith("Error"):
        raise RuntimeError(text)

    return {
        "language": lang,
        "config": config,
        "text": text or "",
    }