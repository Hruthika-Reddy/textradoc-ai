# syntax=docker/dockerfile:1.7
# Multi-stage build: dependencies are resolved in a builder stage, the runtime image
# contains only the virtualenv and the source, and runs as a non-root user.
# One image serves both the API and the Celery worker.

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# ---------------------------------------------------------------- builder
FROM base AS builder
ARG INSTALL_DEV=false
# Comma-separated extras: "ingest,ml,speech" for everything. "ingest" alone suits a
# worker that uses the Gemini/OpenAI embedding APIs (no torch, much smaller image);
# "speech" adds faster-whisper for voice questions (API only).
ARG INSTALL_EXTRAS=ingest,ml,speech
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /build
# CPU-only torch wheels (the default index ships multi-GB CUDA builds).
RUN case ",$INSTALL_EXTRAS," in *,ml,*) \
      pip install torch --index-url https://download.pytorch.org/whl/cpu ;; esac
COPY pyproject.toml ./
COPY app/__init__.py app/__init__.py
# Install dependencies only: the project itself is installed, then removed, so the
# source in /app (bind-mounted in development) is what actually runs.
RUN extras="$INSTALL_EXTRAS"; \
    if [ "$INSTALL_DEV" = "true" ]; then extras="${extras:+$extras,}dev"; fi; \
    pip install ".${extras:+[$extras]}" \
 && pip uninstall -y documind-api

# ---------------------------------------------------------------- runtime
FROM base AS runtime
# Tesseract with English, Hindi, Telugu and Kannada language packs for OCR.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-tel tesseract-ocr-kan \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --system app && useradd --system --gid app --home /app app
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    HF_HOME=/app/.cache/huggingface \
    STORAGE_LOCAL_PATH=/app/data/uploads
WORKDIR /app
COPY --chown=app:app alembic.ini pyproject.toml ./
COPY --chown=app:app app ./app
RUN mkdir -p /app/data/uploads /app/.cache/huggingface && chown -R app:app /app/data /app/.cache
USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
