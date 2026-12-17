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
- `aegis_freq` real implementation (v0.2 — currently a stub that raises NotImplementedError)

Celery Beat (batch 8b) runs in the stack — `nyaraka-beat` container, schedule
in `celery_app.conf.beat_schedule`.

## 10. First-run checklist (lessons from prod validation)

Every prod deployment should verify these — each was a real bug found when
the container stack was first run end-to-end.

### Pre-flight

- [ ] `.env.prod` contains 64-hex values for `POSTGRES_PASSWORD`, `NYARAKA_SECRET_KEY`, `NYARAKA_JWT_SECRET`. `NYARAKA_MASTER_KEY` is in **`.env.prod.mark` only**, not `.env.prod`.
- [ ] `.env.prod` includes `NYARAKA_CELERY_BROKER=redis://nyaraka-redis:6379/0` and `FLASK_APP=nyaraka`.
- [ ] `.dockerignore` excludes `.env`, `.env.*`, `*.env`, `.env.prod`, `.env.prod.mark`.
- [ ] `deploy/certs/` has `fullchain.pem`, `privkey.pem`, `flower.htpasswd`.
- [ ] `requirements.txt` includes `gunicorn`, `flower`, `redis==6.1.0` (5.x crashes workers — kombu needs >= 6.1.0).
- [ ] No stale containers: `docker compose down --remove-orphans`.

### Compose commands — every one needs --env-file

    docker compose --env-file .env.prod -f docker-compose.prod.yml <cmd>

Without `--env-file .env.prod`, compose doesn't interpolate `${POSTGRES_PASSWORD}` — `env_file:` inside services is container-runtime env, not compose substitution.

### After up -d

- [ ] `docker compose ps` — 7 services, db + redis Healthy
- [ ] MASTER_KEY isolation via `docker inspect` (NOT via `exec sh -c 'test -n "$VAR"'` — false positives from host env):
      docker inspect nyaraka_sys-nyaraka-web-1 --format '{{json .Config.Env}}' | ConvertFrom-Json | Select-String MASTER
      # expected: no match
      docker inspect nyaraka_sys-nyaraka-mark-1 --format '{{json .Config.Env}}' | ConvertFrom-Json | Select-String MASTER
      # expected: NYARAKA_MASTER_KEY=<64 hex>
- [ ] `alembic upgrade head` in nyaraka-web
- [ ] `flask --app nyaraka nyaraka create-admin --email ... --password ...`
- [ ] `curl -sk https://localhost/healthz` -> {"status":"ok"}
- [ ] `curl -sk https://localhost/readyz` -> {"status":"ok"}
- [ ] Storage volume shared + writable:
      docker compose exec -T nyaraka-web sh -c 'ls -la /app/storage/'
      # expected: masters/ distributed/ evidence/ owned by nyaraka:nyaraka
- [ ] Redis broker active in workers:
      docker compose exec -T nyaraka-mark python -c "from nyaraka_worker.celery_app import celery_app; print(celery_app.conf.broker_url)"
      # expected: redis://nyaraka-redis:6379/0
- [ ] `python tests/smoke_prod_e2e.py` -> PROD E2E PASS

### Common failure modes

| Symptom | Cause | Fix |
|---|---|---|
| POST /documents 500 | /app/storage root-owned in volume | Dockerfile must mkdir /app/storage/... + chown nyaraka before USER; then docker volume rm and re-up |
| POST /distribute 500 (MASTER_KEY not set) | web trying to build fingerprint | confirm distribution.py uses pending: placeholder, not fingerprint.build |
| POST /distribute 202, task stuck pending | filesystem broker or wrong broker URL | check celery_app.py reads NYARAKA_CELERY_BROKER; docker inspect shows it in mark env |
| worker restarting VersionMismatch | redis-py < 6.1.0 | pin redis==6.1.0 in requirements.txt + pyproject.toml |
| 502 after up --force-recreate subset | nginx DNS cache to stale web IP | full down + up -d (recreates gateway with fresh DNS) |
| flask nyaraka create-admin: "Could not locate Flask app" | FLASK_APP not set | add FLASK_APP=nyaraka to .env.prod; or use flask --app nyaraka prefix |
| host port 5000 in use | another service on same port | change to 5050 in gunicorn/nginx/compose/Dockerfile/dev-env.ps1 |
...(pre-flight + compose note)...
...(...)
