# Getting Started

**Status:** draft

## Prerequisites

- Windows 10/11, macOS, or Linux
- PowerShell 7+ (check with: pwsh --version)
- Docker Desktop 4.x with Docker Compose v2
- Git
- ~8 GB free disk, 4 GB RAM

## 1. Clone

    git clone https://github.com/<org>/nyaraka.git
    cd nyaraka

## 2. Configure environment

    Copy-Item .env.example .env

Edit .env and set:

- NYARAKA_SECRET_KEY - generate with:
  python -c "import secrets;print(secrets.token_hex(32))"
- NYARAKA_MASTER_KEY - same generator - DO NOT commit
- POSTGRES_PASSWORD - any dev value

## 3. Start the stack

    docker compose up -d
    docker compose ps

Expected services: nyaraka-web, nyaraka-mark, nyaraka-decode,
nyaraka-db, nyaraka-redis, nyaraka-flower.

## 4. Apply database migrations

    docker compose exec nyaraka-web alembic upgrade head

## 5. Create the first admin

    docker compose exec nyaraka-web flask nyaraka create-admin `
      --email admin@nyaraka.local `
      --password ChangeMe123!

(Backtick at end of line = continuation in PowerShell; in bash use backslash.)

## 6. Verify

- Open http://localhost:5050/healthz  ->  {"status":"ok"}
- Open http://localhost:5555 (Flower) -> login with credentials from .env

## 7. First end-to-end distribution

Upload a master, add a recipient, distribute, then download the unique copy.

Upload master (PowerShell; curl.exe avoids the PS alias for Invoke-WebRequest):

    curl.exe -X POST http://localhost:5050/documents `
      -H "Authorization: Bearer <token>" `
      -F "file=sample.pdf"

Note: in native curl the form flag is -F "file=@sample.pdf" - the
@ prefix tells curl to read bytes from a local file. We omit it here only
because PowerShell sometimes eats the @ during paste.

Add recipient:

    curl.exe -X POST http://localhost:5050/recipients `
      -H "Authorization: Bearer <token>" `
      -H "Content-Type: application/json" `
      -d "{\"name\":\"Alice\",\"email\":\"alice@example.com\"}"

Distribute:

    curl.exe -X POST http://localhost:5050/documents/<doc_id>/distribute `
      -H "Authorization: Bearer <token>" `
      -H "Content-Type: application/json" `
      -d "{\"recipient_ids\":[\"<recipient_id>\"]}"

Poll GET /documents/<doc_id>/distributions until status=done, then
GET /download/<distribution_id> to fetch Alice's fingerprinted copy.

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| nyaraka-web restarts in a loop | Check .env has all required keys |
| alembic upgrade head fails | DB not ready - wait 5s, retry |
| Worker idle, task never runs | Queue name mismatch - check worker/celery_app.py |
| 401 on all endpoints | Token expired - re-login at /auth/login |
