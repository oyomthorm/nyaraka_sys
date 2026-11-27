# Deployment

Nyaraka runs as a six-service container stack behind Nginx. This document
describes the production-style deployment on a single host.

## Stack

| Service | Purpose | Port (host) |
|---|---|---|
| nginx | HTTP front door, proxies to api and flower | 8080 |
| api | Flask control plane (Flask + SQLAlchemy + JWT) | internal 5000 |
| celery-worker | Data plane: mark + decode tasks | internal |
| flower | Celery monitoring dashboard | internal 5555 (via nginx /flower/) |
| postgres | Ledger (audit chain + application rows) | 5433 |
| redis | Broker for Celery | internal 6379 |

Persistent state lives in two places:
- `postgres_data` Docker volume (DB)
- `./storage/` bind mount (masters, distributed, evidence — content-addressed files)

Redis has no persistence. The broker only carries in-flight tasks; in-flight
tasks are lost on Redis restart. This is the correct behaviour for v0.1.

## Prerequisites

- Docker Desktop 4.100 or later (ships Docker CLI 29.x). Docker Desktop is
  required on Windows because it bundles WSL2 and a Linux VM.
- WSL2 enabled. Verify with `wsl --status`. Expect `Default Version: 2`.
- 8 GB RAM recommended; 4 GB minimum.
- Ports 8080 and 5433 free on the host.

## Environment file: .env.docker

`.env.docker` is required and is in `.gitignore` (do not commit). Copy from
`.env.docker.example` and fill in real values.

Required variables:

- `NYARAKA_SECRET_KEY` — 64 hex chars
- `NYARAKA_JWT_SECRET` — 64 hex chars
- `NYARAKA_MASTER_KEY` — 64 hex chars. Must match `.env` if you want
  continuity with native-mode distributions. A different key means previously
  distributed payloads become undecodable in-container.
- `DATABASE_URL=postgresql://nyaraka:devpassword@postgres:5432/nyaraka`
- `REDIS_URL=redis://redis:6379/0`
- `NYARAKA_CELERY_BROKER=redis`

Generate real secrets once:

    python -c "import secrets; print(secrets.token_hex(32))"

Use the output three times (one for each of the three secrets).

## First run

    docker compose build
    docker compose up -d
    Start-Sleep -Seconds 25
    docker compose ps

Expect six services. Postgres, redis, and api should show `(healthy)`;
celery-worker, flower, and nginx should show `Up`.

Create an admin user:

    docker compose exec api flask nyaraka create-admin --email admin@example.com --password <pw>

Verify:

    curl http://127.0.0.1:8080/
    # {"service": "nyaraka", "version": "0.1.0", "endpoints": {...}}

    curl http://127.0.0.1:8080/readyz
    # {"status": "ok"}

Flower:

    http://127.0.0.1:8080/flower/   basic auth: admin / changeme

## Updating the stack

`docker compose build` and `docker compose up -d` are separate operations:

- `build` produces new images on disk
- `up -d --force-recreate <service>` replaces the running container with the new image

After any change to `requirements.txt`, `Dockerfile`, or source under
`nyaraka/`, `nyaraka_engine/`, or `nyaraka_worker/`, run both:

    docker compose build --no-cache api celery-worker flower
    docker compose up -d --force-recreate api celery-worker flower

`--no-cache` is belt-and-suspenders after a requirements change. The Docker
layer cache usually invalidates on the COPY, but `--no-cache` removes any
doubt at the cost of a 3-6 min rebuild.

Never rebuild only `api` when requirements changed. `celery-worker` and
`flower` share the same image; they will crash on startup with a missing
module even if `api` works.

## Scaling the worker

Batch 6b added a Postgres advisory lock around `write_audit()`. This makes
`celery-worker --concurrency=N` safe for any N. The default is 4.

To increase:

    # Edit docker-compose.yml: --concurrency=4 -> --concurrency=8
    docker compose up -d --force-recreate celery-worker

Multiple worker replicas are also supported:

    docker compose up -d --scale celery-worker=2

The advisory lock serializes audit writes across all replicas. No further
synchronization is needed.

## Teardown

    docker compose stop      # stop, preserve everything
    docker compose down      # stop + remove containers, preserve volumes
    docker compose down -v   # **DESTRUCTIVE** removes postgres_data volume

`down -v` wipes the database. `./storage/` is a bind mount so it survives,
but DB rows that reference those files are gone. Do not run `down -v` without
a backup (see `operations.md`).

## Common failures

### api restarts, log shows psycopg2.OperationalError: could not connect

Postgres healthcheck has not passed yet. Wait 15-20 seconds and re-check
`docker compose ps`. If it still fails, `docker compose logs postgres`. A
failed cluster init is rare and usually a host volume permission issue.

### celery-worker restarts, log shows ModuleNotFoundError: packaging or redis

The image was built before the dependency was added, and `docker compose up
-d` reused the old image. Fix:

    docker compose build --no-cache celery-worker
    docker compose up -d --force-recreate celery-worker

### nginx restarts, log shows host not found in upstream flower:5555

Static upstream blocks resolve hostnames once at startup. The committed
`nginx/nginx.conf` uses `resolver 127.0.0.11` plus variable `proxy_pass`,
which resolves at request time and does not fail on startup. If you see this,
confirm `nginx/nginx.conf` matches the committed version, then
`docker compose restart nginx`.

### 502 Bad Gateway on /flower/

Flower is not running. `docker compose ps` to see if `flower` is Restarting.
`docker compose logs flower` shows the crash. Most common today is a missing
dependency (same as the worker). Fix as above.

### 502 Bad Gateway on everything

Api is down or nginx has a stale upstream IP. `docker compose ps` shows if
`api` is `Up (healthy)`. If it is, `docker compose exec nginx nginx -s reload`
refreshes the config without restarting nginx.

## Six hard-won lessons

These are the bugs that cost the most time during the first container
bring-up. All are fixed in the current tree; documenting them so they do not
return.

1. **kombu 5.7.0 imports `packaging.version` at module load** but does not
   declare `packaging` as a dependency. `python:3.13-slim` does not ship
   `packaging`. Add `packaging>=23.0` to `requirements.txt`.

2. **kombu Redis transport needs `redis-py`**, but celery and flower do not
   pull it in transitively. Add `redis>=5.0.0` to `requirements.txt`. Without
   it, worker and flower crash with `AttributeError: 'NoneType' object has
   no attribute 'Redis'` when kombu tries to subclass `redis.Redis`.

3. **`docker compose build` does not restart containers.** `up -d
   --force-recreate <service>` is required. Without it, `docker compose logs`
   shows logs from the stale container, which look identical to a pre-build
   failure and can send you down a debugging rabbit hole.

4. **Nginx static upstream blocks cache DNS at startup.** If the upstream
   container restarts (new IP), nginx keeps using the old IP and returns 502.
   Fix: `resolver 127.0.0.11 valid=10s ipv6=off;` plus `set $upstream
   "http://host:port"; proxy_pass $upstream;`. Combine with `nginx -s reload`
   after config changes.

5. **pywin32 is Windows-only.** `kombu.transport.filesystem` imports it on
   Windows; nothing else needs it. Marker: `pywin32>=308; sys_platform ==
   "win32"` in `requirements.txt`.

6. **Docker Desktop 4.100+ ships a single `docker.exe` CLI.** Older docs
   (including our own early notes) refer to `com.docker.cli.exe` as the engine
   binary. That file no longer exists; `docker.exe` is the full CLI. Diagnose
   `docker: command not found` by checking
   `C:\Program Files\Docker\Docker\resources\bin\docker.exe` exists and is on
   PATH.

