# Multi-purpose image: serves API, Celery worker, and Flower.
# Each service overrides the CMD in docker-compose.yml.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates libgomp1 curl \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY nyaraka/ ./nyaraka/
COPY nyaraka_engine/ ./nyaraka_engine/
COPY nyaraka_worker/ ./nyaraka_worker/
COPY migrations/ ./migrations/
COPY alembic.ini pyproject.toml ./

RUN mkdir -p /app/storage/masters /app/storage/distributed /app/storage/evidence

EXPOSE 5000
CMD ["flask", "run", "--host=0.0.0.0", "--port=5000"]

