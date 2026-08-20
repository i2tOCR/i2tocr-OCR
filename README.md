# i2t Persian OCR API

Persian (`fas`) and mixed Persian/English (`fas+eng`) OCR with two runtimes:

- Cloudflare Workers AI for free hosted deployment without a server or Docker.
- FastAPI, Tesseract, Pillow, and OpenCV for local/Docker execution.

## API

Both endpoints run OCR directly and return the same response:

- `POST /ocr`
- `POST /ocr/sync` (kept for compatibility with existing clients)

`multipart/form-data` fields:

| Field | Default | Example |
| --- | --- | --- |
| `file` | required | JPEG, PNG, HEIC, WebP, TIFF |
| `lang` | `fas` | `fas` or `fas+eng` |
| `config` | `--psm 6` | `--psm 4` |

The deployed Cloudflare Worker requires an `X-API-Key` header.

```bash
curl -X POST 'https://i2tocr-persian-ocr.YOUR_SUBDOMAIN.workers.dev/ocr/sync' \
  -H 'X-API-Key: YOUR_API_KEY' \
  -F 'file=@persian-document.jpg' \
  -F 'lang=fas+eng' \
  -F 'config=--psm 6'
```

Successful response:

```json
{
  "status": "success",
  "data": {
    "language": "fas+eng",
    "config": "--psm 6",
    "text": "متن شناسایی‌شده"
  },
  "detail": null
}
```

The local FastAPI runtime also exposes interactive documentation at `/docs`.

## Deploy to Cloudflare Workers

Follow [CLOUDFLARE.md](CLOUDFLARE.md). The hosted implementation uses
Cloudflare's multilingual AI document conversion, which internally uses the
Gemma vision model for OCR. It runs on the Workers/Workers AI free allocation
and does not use the Dockerfile.

## Local development

Install Tesseract and its Persian data first. Then:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn main:app --reload
```

Or run the complete image:

```bash
docker compose up --build
```

Run tests with:

```bash
python -m pytest -q
```

GitHub Actions verifies both implementations: it tests and builds the local
Docker/Tesseract service, then type-checks and tests the Cloudflare Worker.

## iOS request requirements

Send an HTTPS `multipart/form-data` request containing the image, `lang=fas`
(or `fas+eng`), and `config=--psm 6`. Set `X-API-Key` when enabled. The result
is UTF-8 JSON, so Swift's `JSONDecoder` preserves Persian text without any
manual encoding conversion.
