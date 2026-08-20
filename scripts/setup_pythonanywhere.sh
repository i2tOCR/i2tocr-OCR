#!/usr/bin/env bash
set -euo pipefail

PA_USER="${USER:?PythonAnywhere username is unavailable}"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"
TESSDATA_DIR="${PROJECT_DIR}/tessdata"

if [[ "${PROJECT_DIR}" != "/home/${PA_USER}/i2tocr-OCR" ]]; then
  echo "Expected the repository at /home/${PA_USER}/i2tocr-OCR"
  echo "Current path: ${PROJECT_DIR}"
  exit 1
fi

python3.12 -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/python" -m pip install --upgrade pip
"${VENV_DIR}/bin/python" -m pip install -r "${PROJECT_DIR}/requirements.txt"
"${VENV_DIR}/bin/python" -m pip install pythonanywhere

mkdir -p "${TESSDATA_DIR}"
curl --fail --location \
  --output "${TESSDATA_DIR}/fas.traineddata" \
  "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/fas.traineddata"
curl --fail --location \
  --output "${TESSDATA_DIR}/eng.traineddata" \
  "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata"

GENERATED_API_KEY="$("${VENV_DIR}/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))')"

{
  printf 'API_KEY=%s\n' "${GENERATED_API_KEY}"
  printf 'CORS_ORIGINS=*\n'
  printf 'CORS_ALLOW_CREDENTIALS=false\n'
  printf 'MAX_FILE_MB=5\n'
  printf 'MAX_IMAGE_PIXELS=12000000\n'
  printf 'OCR_TIMEOUT_SECONDS=60\n'
  printf 'OCR_MAX_CONCURRENCY=1\n'
  printf 'TESSDATA_PREFIX=%s\n' "${TESSDATA_DIR}"
} > "${PROJECT_DIR}/.env"
chmod 600 "${PROJECT_DIR}/.env"

TESSDATA_PREFIX="${TESSDATA_DIR}" tesseract --list-langs

echo
echo "PythonAnywhere dependencies and Persian OCR data are ready."
echo "Save this API key in a secure place:"
echo "${GENERATED_API_KEY}"
