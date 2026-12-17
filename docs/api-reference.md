# API Reference

**Status:** draft

Base URL (dev): `http://localhost:5050`

Auth: `Authorization: Bearer <JWT>` on all routes except `/auth/*` and `/healthz`.

## Auth

| Method | Path | Body | Response |
|--------|------|------|----------|
| POST | /auth/login | {email, password} | {access_token, expires_in} |
| POST | /auth/refresh | {refresh_token} | {access_token} |

## Documents

| Method | Path | Auth | Body | Response |
|--------|------|------|------|----------|
| POST | /documents | admin | multipart file | {id, filename, original_hash} |
| GET | /documents | admin, auditor | - | [{id, filename, created_at}] |
| GET | /documents/{id} | admin, auditor | - | {id, filename, distributions} |
| DELETE | /documents/{id} | admin | - | 204 (soft delete, ledger preserved) |

## Recipients

| Method | Path | Auth | Body |
|--------|------|------|------|
| POST | /recipients | admin | {name, email} |
| GET | /recipients | admin, auditor | - |
| DELETE | /recipients/{id} | admin | - |

## Distribution

| Method | Path | Auth | Body | Response |
|--------|------|------|------|----------|
| POST | /documents/{id}/distribute | admin | {recipient_ids, method?} | {queued, task_ids} -> 202 |
| GET | /documents/{id}/distributions | admin, auditor | - | [{recipient, status, distributed_at}] |
| GET | /download/{distribution_id} | owner | - | file stream |

## Forensics

| Method | Path | Auth | Body | Response |
|--------|------|------|------|----------|
| POST | /forensics/decode | admin, auditor | multipart file | {evidence_id, matched_recipient?, confidence} |
| GET | /forensics/evidence/{id} | admin, auditor | - | full report |

## Health and Meta

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | /healthz | none | liveness |
| GET | /readyz | none | readiness (DB + Redis reachable) |
| GET | /metrics | admin | Prometheus exposition (text/plain v0.0.4) |

## Error format

    { "error": { "code": "RECIPIENT_NOT_FOUND", "message": "...", "details": {} } }

## HTTP status codes

- 400 - validation error
- 401 - unauthenticated
- 403 - role denied
- 404 - missing
- 409 - conflict
- 422 - semantic error
- 429 - rate-limited
- 500 - internal
