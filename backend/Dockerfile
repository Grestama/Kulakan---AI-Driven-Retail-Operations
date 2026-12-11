# Kulakan Backend — Production Multi-Stage Dockerfile (FastAPI + Uvicorn)
# Security & Cost Control Invariants:
# - Non-root runtime user (`kulakan`)
# - AI_INFERENCE_ENABLED=false by default (NO model weights downloaded or loaded at build/startup)
# - Production ASGI server without `--reload`
# - Health check hits lightweight liveness endpoint `/health` (never triggers AI inference)

FROM python:3.13-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY app ./app

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install ".[cv]"

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_HOST=0.0.0.0 \
    APP_PORT=8000 \
    UVICORN_WORKERS=2 \
    AI_INFERENCE_ENABLED=false

WORKDIR /app

# Runtime libs for headless OpenCV & psycopg (NO AI weights or OCR binaries auto-installed)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libgomp1 \
    libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash kulakan

COPY --from=builder /opt/venv /opt/venv
COPY --chown=kulakan:kulakan app ./app
COPY --chown=kulakan:kulakan migrations ./migrations
COPY --chown=kulakan:kulakan scripts ./scripts
COPY --chown=kulakan:kulakan alembic.ini pyproject.toml ./

USER kulakan

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port=os.environ.get('APP_PORT','8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host ${APP_HOST:-0.0.0.0} --port ${APP_PORT:-8000} --workers ${UVICORN_WORKERS:-2} --proxy-headers --timeout-graceful-shutdown 30"]
