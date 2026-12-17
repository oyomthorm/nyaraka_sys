# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        tesseract-ocr \
        curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .
RUN pip install -e . --no-deps

RUN mkdir -p /app/storage/masters /app/storage/distributed /app/storage/evidence \
    && useradd -m -u 1001 nyaraka \
    && chown -R nyaraka:nyaraka /app /app/storage
USER nyaraka

EXPOSE 5050
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:5050/healthz || exit 1

CMD ["gunicorn", "-c", "deploy/gunicorn.conf.py", "nyaraka:create_app()"]
