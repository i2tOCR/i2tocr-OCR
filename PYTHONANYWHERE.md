# Deploy on PythonAnywhere without a payment card

This guide targets a free Beginner account. It uses PythonAnywhere's installed
Tesseract binary and stores the Persian and English language models inside your
home directory. Docker, Redis, Celery, a VPS, and a static IP are not required.

## 1. Create the account

Create a free account at <https://www.pythonanywhere.com/registration/register/beginner/>.
Your public API hostname will be:

```text
https://YOUR_USERNAME.pythonanywhere.com
```

On **Account > System image**, select the newest `innit` image if your account
uses an older image. It provides Python 3.12 on Ubuntu 22.04.

## 2. Prepare the project

Open a **Bash console** in PythonAnywhere and run:

```bash
git clone https://github.com/i2tOCR/i2tocr-OCR.git
cd i2tocr-OCR
bash scripts/setup_pythonanywhere.sh
```

The script creates a Python 3.12 virtual environment, installs the project,
downloads `fas.traineddata` and `eng.traineddata` from the official Tesseract
repository, and prints a generated API key. Save that key for the iOS app.

Verify Persian support:

```bash
cd ~/i2tocr-OCR
set -a
source .env
set +a
tesseract --list-langs
```

The output must contain both `fas` and `eng`.

## 3. Create the FastAPI website

Replace both occurrences of `YOUR_USERNAME`, then run this as one command:

```bash
~/i2tocr-OCR/.venv/bin/pa website create \
  --domain YOUR_USERNAME.pythonanywhere.com \
  --command '/home/YOUR_USERNAME/i2tocr-OCR/.venv/bin/uvicorn --app-dir /home/YOUR_USERNAME/i2tocr-OCR --uds ${DOMAIN_SOCKET} main:app'
```

Open this URL in a browser:

```text
https://YOUR_USERNAME.pythonanywhere.com/
```

It should return JSON with `"status": "ok"`. API documentation is available
at `https://YOUR_USERNAME.pythonanywhere.com/docs`.

## 4. Test OCR

Upload a Persian image into your PythonAnywhere home directory, then run:

```bash
cd ~/i2tocr-OCR
API_KEY_VALUE="$(sed -n 's/^API_KEY=//p' .env)"
curl --fail-with-body \
  -H "X-API-Key: ${API_KEY_VALUE}" \
  -F 'file=@/home/YOUR_USERNAME/persian-test.jpg' \
  -F 'lang=fas+eng' \
  -F 'config=--psm 6' \
  https://YOUR_USERNAME.pythonanywhere.com/ocr/sync
```

## 5. Configure iOS

```swift
let url = URL(
    string: "https://YOUR_USERNAME.pythonanywhere.com/ocr/sync"
)!

request.setValue(
    "THE_API_KEY_PRINTED_BY_THE_SETUP_SCRIPT",
    forHTTPHeaderField: "X-API-Key"
)
```

Send `lang=fas` for Persian-only images and `lang=fas+eng` for mixed text.

## Updating after a GitHub push

In a PythonAnywhere Bash console:

```bash
cd ~/i2tocr-OCR
git pull --ff-only
~/i2tocr-OCR/.venv/bin/pa website reload \
  --domain YOUR_USERNAME.pythonanywhere.com
```

Free PythonAnywhere web apps expire after one month unless renewed from the
dashboard. They also have one web worker and limited storage, so keep OCR
concurrency at `1` and use images smaller than 5 MB.
