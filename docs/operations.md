# Operations runbook

Day-2 operations for a running Nyaraka container stack. First-run setup is in
`deployment.md`. Backup/restore procedure is in `operations/backup-restore.md`.

## Health checks

Quick status:

    docker compose ps

Healthy state:

    nyaraka_sys-api-1             Up ... (healthy)
    nyaraka_sys-celery-worker-1   Up
    nyaraka_sys-flower-1          Up
    nyaraka_sys-nginx-1           Up
    nyaraka_sys-postgres-1        Up ... (healthy)
    nyaraka_sys-redis-1           Up ... (healthy)

Detailed probes:

    curl http://127.0.0.1:8080/healthz                                    # liveness
    curl http://127.0.0.1:8080/readyz                                     # DB reachable
    docker compose exec celery-worker celery -A nyaraka_worker.celery_app inspect ping
    docker compose exec postgres pg_isready -U nyaraka -d nyaraka
    docker compose exec redis redis-cli ping

## Logs

    docker compose logs -f                       # all services, tail-follow
    docker compose logs -f api                   # one service
    docker compose logs api --tail 100 --no-color

## Restart, stop, start

    docker compose restart api                   # single service
    docker compose stop                          # stop all, preserve containers
    docker compose start                         # restart stopped containers
    docker compose up -d                         # ensure everything is running

## Rotating the master key

The master key is the AES-256-GCM key that fingerprints encrypt under. Two
scenarios.

### A. Rotate but keep existing distributions decodable

There is no built-in command. The steps:
1. Export every `Distribution.fingerprint_payload` under the old key.
2. Decrypt with old key, re-encrypt with new key.
3. Update `fingerprint_payload` rows.
4. Deploy new key to `.env.docker` and `.env`.
5. `docker compose up -d --force-recreate api celery-worker`.

This is scripting, not a supported operation. Coordinate downtime.

### B. Invalidate all existing distributions

The simpler path. Stop the stack, change `NYARAKA_MASTER_KEY` in `.env.docker`
and `.env`, bring the stack up, redistribute from scratch:

    docker compose down
    # edit .env.docker and .env: change NYARAKA_MASTER_KEY
    docker compose up -d --force-recreate

All existing Distribution rows now have undecodable payloads. Forensics
returns `confidence="none"` for old watermarked copies. This is a real
consequence; do not rotate casually.

## Purging volumes (DESTRUCTIVE)

    docker compose down -v

Removes the `postgres_data` volume. The DB is lost. `./storage/` files
survive but orphan. Only run after a backup (see
`operations/backup-restore.md`).

## Backup

Automated backup is not wired up in v0.1. Manual:

    # DB
    docker compose exec postgres pg_dump -U nyaraka nyaraka > nyaraka-$(Get-Date -Format yyyyMMdd-HHmmss).sql

    # Storage
    Copy-Item -Recurse ./storage ./storage-backup-$(Get-Date -Format yyyyMMdd-HHmmss)

Both are needed. The DB references file paths that live under `./storage/`.
A DB-only backup produces dangling references after restore.

## Prometheus metrics

Admin-only endpoint:

    curl -sk -H "Authorization: Bearer <admin-jwt>" https://localhost/metrics

Returns Prometheus text exposition. Scrape config example:

    scrape_configs:
      - job_name: nyaraka
        scheme: https
        tls_config: { insecure_skip_verify: true }  # self-signed
        static_configs:
          - targets: ["localhost:443"]
        metrics_path: /metrics
        authorization:
          type: Bearer
          credentials: <long-lived admin JWT>

Manual check (dev):

    curl -sk https://localhost/metrics \
        -H "Authorization: Bearer $(curl -sk -X POST https://localhost/auth/login \
            -H 'Content-Type: application/json' \
            -d '{"email":"admin@nyaraka.local","password":"ChangeMe123!"}' \
            | jq -r .access_token)" | head -20

**Not yet implemented:** request-level counters and latency histograms. Those
require `prometheus_client.multiprocess` mode with `PROMETHEUS_MULTIPROC_DIR`
set in the container — scheduled for v0.2.

## Audit chain verification

The chain is verified by any call that touches `verify_chain()` and by an
explicit CLI command:

    docker compose exec api flask nyaraka verify-audit-chain

Expected: `Audit chain OK.` If it returns a row id instead, the chain is
broken at that row. Investigate tampering or a bug in `write_audit()`.

**Automated:** Celery Beat runs `nyaraka.verify_audit_chain` nightly at
02:00 UTC. Result visible in Flower (task result) — `{"ok": true}` = intact,
`{"ok": false, "broken_row_id": "<id>"}` = broken at that row. Failure also
logs `[periodic] AUDIT CHAIN BROKEN at row <id>` to the `nyaraka-mark` or
`nyaraka-decode` worker stdout. See
`security.md` for the chain design.

## Disk usage

    docker system df
    Get-ChildItem -Recurse ./storage | Measure-Object -Property Length -Sum

Content-addressed storage deduplicates by SHA-256. Two uploads of the same PDF
share one file. Expect ~10 KB per marked PDF and a few MB per document master.

## Scaling the worker

`celery-worker --concurrency=N` is safe for any N (advisory lock on
`write_audit()`). To increase:

    # Edit docker-compose.yml: --concurrency=4 -> --concurrency=8
    docker compose up -d --force-recreate celery-worker

For multiple replicas:

    docker compose up -d --scale celery-worker=2

The advisory lock serializes across replicas. No further synchronization is
needed.

## Updating the app

After `git pull` or local code changes:

    docker compose build --no-cache api celery-worker flower
    docker compose up -d --force-recreate api celery-worker flower

Smoke suite:

    .\.venv\Scripts\python.exe tests\smoke_e2e.py
    docker compose exec api flask nyaraka verify-audit-chain

If both are green, the deploy is complete.

