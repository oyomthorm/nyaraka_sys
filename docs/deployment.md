# Deployment Guide

**Status:** draft

Target: single-host Docker Compose. Kubernetes manifests in deploy/k8s/ are
a v0.3 concern.

## 1. Two modes

| Mode | When | DB | Broker |
|------|------|----|--------|
| Dev (Windows, native) | local iteration | PostgreSQL 17 on localhost:5432 | Celery filesystem |
| Prod (Docker Compose) | staging + production | postgres:16 in container | Redis 7 |

Dev mode is what `docs/getting-started.md` describes. Prod mode is below.

## 2. Server prerequisites (prod)

- Ubuntu 22.04 LTS or Windows 10/11 with Docker Desktop 4.x
- Docker Engine 24+ / Compose v2
- 2 vCPU / 4 GB RAM minimum
- TLS certificate (fullchain.pem + privkey.pem) in deploy/certs/

## 3. Files that compose the prod stack

| File | Purpose |
|------|---------|
| Dockerfile | Multi-stage python:3.12-slim image |
| docker-compose.prod.yml | 7 services: db, redis, web, mark, decode, flower, gateway |
| deploy/gunicorn.conf.py | 4 workers x 2 threads |
| deploy/nginx.conf | TLS termination + /flower basic auth |
| .env.prod.example | template - copy to .env.prod |

## 4. First-time deployment

    cp .env.prod.example .env.prod
    # edit .env.prod: fill POSTGRES_PASSWORD, NYARAKA_* keys
    mkdir -p deploy/certs
    # place fullchain.pem, privkey.pem, flower.htpasswd in deploy/certs/

    docker compose -f docker-compose.prod.yml build
    docker compose -f docker-compose.prod.yml up -d
    docker compose -f docker-compose.prod.yml exec nyaraka-web alembic upgrade head
    docker compose -f docker-compose.prod.yml exec nyaraka-web \\
        flask nyaraka create-admin --email admin@yourorg.local

Verify:

    curl -k https://localhost/healthz       # {"status":"ok"}
    curl -k https://localhost/readyz        # {"status":"ok"}
    docker compose -f docker-compose.prod.yml ps

## 5. Upgrades

    git pull
    docker compose -f docker-compose.prod.yml build
    docker compose -f docker-compose.prod.yml up -d
    docker compose -f docker-compose.prod.yml exec nyaraka-web alembic upgrade head

Zero-downtime upgrade (when web is scaled >1) - see docs/operations.md.

## 6. Environment variables

| Variable | Required | Example |
|----------|----------|---------|
| POSTGRES_PASSWORD | yes | 64-hex |
| NYARAKA_SECRET_KEY | yes | 64-hex |
| NYARAKA_JWT_SECRET | yes | 64-hex |
| NYARAKA_MASTER_KEY | yes (mark only) | 64-hex |
| NYARAKA_LOG_LEVEL | yes | info |
| NYARAKA_FORCE_HTTPS | yes | true |

**NYARAKA_MASTER_KEY must NOT be present in the nyaraka-web container.**
Only nyaraka-mark needs it. See docs/security.md section 3.

## 7. Scaling

| Service | Scale rule |
|---------|-----------|
| nyaraka-web | horizontal behind gateway |
| nyaraka-mark | scale by queue depth (Flower metric) |
| nyaraka-decode | usually 1 |
| nyaraka-db | vertical first, then read replica |

## 8. Backups

See docs/operations/backup-restore.md.

## 9. What is NOT in this stack yet

- Kubernetes manifests (v0.3)
- Celery Beat (Batch 7)
- aegis_freq real implementation (Batch 7)
