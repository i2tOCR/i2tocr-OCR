# i2t Persian OCR API

A small, single-container FastAPI service for Persian (`fas`) and mixed
Persian/English (`fas+eng`) OCR. It uses Tesseract, Pillow, and OpenCV and does
not require Redis, Celery, a VPS, or a static IP.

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

If `API_KEY` is configured, also send it in the `X-API-Key` header.

```bash
curl -X POST 'https://YOUR-SERVICE.onrender.com/ocr/sync' \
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

Interactive API documentation is available at `/docs`.

## Deploy without a card on PythonAnywhere

Follow [PYTHONANYWHERE.md](PYTHONANYWHERE.md) for the complete deployment guide.
The resulting endpoint is:

```text
https://YOUR_USERNAME.pythonanywhere.com/ocr/sync
```

The setup downloads Persian and English Tesseract language data into the
account and generates the API key required by the iOS app.

## Optional: deploy from GitHub to Render

1. Push this repository to GitHub.
2. In Render, choose **New > Blueprint**.
3. Connect the repository. Render reads `render.yaml`, builds the Docker image,
   creates a free web service, and generates an `API_KEY`.
4. Open the service's **Environment** page and copy `API_KEY` into the secure
   configuration used by the iOS app.
5. Use the generated HTTPS URL, for example
   `https://i2tocr-persian-ocr.onrender.com/ocr/sync`.

Free Render services sleep after inactivity, so the first request after an idle
period can be slow. Use a paid instance when predictable latency is required.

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

GitHub Actions verifies the Persian Tesseract language pack, runs the API tests,
and builds the deployment image on every push to `main` and every pull request.

## iOS request requirements

Send an HTTPS `multipart/form-data` request containing the image, `lang=fas`
(or `fas+eng`), and `config=--psm 6`. Set `X-API-Key` when enabled. The result
is UTF-8 JSON, so Swift's `JSONDecoder` preserves Persian text without any
manual encoding conversion.
