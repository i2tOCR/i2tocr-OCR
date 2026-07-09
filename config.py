"""
Shared settings from environment.

- Local: copy `.env.example` → `.env` (optional); defaults use Redis on localhost.
- Docker Compose: `docker-compose.yml` sets Redis hostnames for containers.
- Backend deploy: set the same variables in your platform (K8s, PaaS, etc.).
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

# Celery / Redis — defaults suit local dev (Redis on host, port 6379).
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)


def _cors_origins_list() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "*").strip()
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    return parts if parts else ["*"]


CORS_ORIGINS = _cors_origins_list()
_env_creds = os.environ.get("CORS_ALLOW_CREDENTIALS", "").lower() in ("1", "true", "yes")
# Wildcard origin is incompatible with credentialed requests in browsers.
CORS_ALLOW_CREDENTIALS = _env_creds and "*" not in CORS_ORIGINS
