"""Limit upload work before the multipart parser and OCR engine run."""

import asyncio
import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

import config

OCR_PATHS = {"/ocr", "/ocr/sync"}


def error_response(status: int, detail: str, headers=None) -> JSONResponse:
    return JSONResponse(
        {"status": "failure", "data": None, "detail": detail},
        status_code=status,
        headers=headers,
    )


class OCRRequestLimits:
    def __init__(self, app):
        self.app = app
        self.slots = asyncio.Semaphore(config.OCR_MAX_CONCURRENCY)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in OCR_PATHS:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        key = headers.get("x-api-key", "")
        if config.API_KEY and not secrets.compare_digest(key.encode(), config.API_KEY.encode()):
            await error_response(401, "Missing or invalid API key.")(scope, receive, send)
            return
        content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type != "multipart/form-data":
            await error_response(415, "Request must use multipart/form-data.")(scope, receive, send)
            return

        limit = config.MAX_FILE_BYTES + config.MULTIPART_OVERHEAD_BYTES
        too_large = error_response(413, f"File exceeds the {config.MAX_FILE_MB} MB limit.")
        length = headers.get("content-length")
        if length is not None:
            try:
                declared_length = int(length)
                if declared_length < 0:
                    raise ValueError
            except ValueError:
                await error_response(400, "Invalid Content-Length.")(scope, receive, send)
                return
            if declared_length > limit:
                await too_large(scope, receive, send)
                return

        if self.slots.locked():
            await error_response(429, "OCR is busy. Try again shortly.", {"Retry-After": "2"})(scope, receive, send)
            return

        async with self.slots:
            body = bytearray()
            try:
                async with asyncio.timeout(config.OCR_UPLOAD_TIMEOUT_SECONDS):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        chunk = message.get("body", b"")
                        if len(body) + len(chunk) > limit:
                            await too_large(scope, receive, send)
                            return
                        body.extend(chunk)
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                await error_response(408, "Image upload timed out.")(scope, receive, send)
                return

            async def replay():
                if body:
                    data = bytes(body)
                    body.clear()
                    return {"type": "http.request", "body": data, "more_body": False}
                return await receive()

            # Even an empty HTTP body must be replayed once so the form parser can finish.
            if not body:
                await error_response(400, "Uploaded file is empty.")(scope, receive, send)
                return
            await self.app(scope, replay, send)
