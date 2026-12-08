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

## Render Free deployment

Connect this GitHub repository as a Blueprint using `render.yaml`. The service
runs the Docker image on the free web plan, checks `/ready` before routing
traffic, and leaves automatic deploys off so GitHub Actions can deploy only a
revision that passed CI.

Set `RENDER_DEPLOY_HOOK_URL` as a GitHub Actions secret and `RENDER_OCR_URL` as an
Actions variable containing the HTTPS service URL. Then run **Test and deploy
OCR API** on `main`. The deploy job waits for `/ready` to identify the exact
commit and sends synthetic Persian, mixed-language, and blank images to both
OCR endpoints. For an authenticated service, set the Render `API_KEY` and the
matching GitHub Actions secret `OCR_API_KEY`. The public web client uses no API
key, so omit `API_KEY` for that deployment or use a server-side proxy.

After the smoke test succeeds, set the web client's `ocr-endpoint` and the iOS
cloud endpoint to `https://YOUR-SERVICE.onrender.com/ocr/sync`. For local
verification, run Docker Compose and execute
`python3 scripts/smoke_ocr.py http://127.0.0.1:8000`.
