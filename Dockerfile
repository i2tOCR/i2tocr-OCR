ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}

WORKDIR /app

# Native OCR engine and language packs. OpenCV uses the headless wheel.
ARG DEBIAN_MIRROR=https://deb.debian.org
RUN sed -i \
    -e 's|http://deb.debian.org/debian-security|https://security.debian.org/debian-security|g' \
    -e "s|http://deb.debian.org/|${DEBIAN_MIRROR}/|g" /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-fas \
    tesseract-ocr-deu \
    tesseract-ocr-fra \
    tesseract-ocr-jpn \
    tesseract-ocr-ara \
    tesseract-ocr-spa \
    tesseract-ocr-por \
    tesseract-ocr-rus \
    tesseract-ocr-chi-sim \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py main.py request_limits.py utils.py ./

RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
