# Nyaraka

> **Nyaraka** (Swahili: *"documents"*) - forensic document distribution and
> leak-attribution platform.

Nyaraka embeds an invisible, per-recipient fingerprint into every copy of a
document it distributes. When a copy leaks, Nyaraka tells you exactly which
recipient's copy it came from - with a cryptographically signed, tamper-evident
ledger as evidence.

## What it does

- Upload a master document (PDF, later: DOCX, images).
- Add recipients and distribute - each copy is uniquely fingerprinted.
- Upload a leaked file -> receive an attribution report with recipient,
  timestamp, and confidence.

## Architecture at a glance

- **Control plane** - Flask API (`nyaraka-web`) handles auth, upload, and
  distribution orchestration.
- **Data plane** - Celery workers (`nyaraka-mark`, `nyaraka-decode`) run the
  heavy watermark engine.
- **Ledger** - PostgreSQL, append-only audit trail. This is the evidence.

## Documentation

Start at `docs/index.md`. Suggested reading order:

1. docs/architecture.md
2. docs/getting-started.md
3. docs/database-schema.md
4. docs/watermarking.md
5. docs/api-reference.md
6. docs/security.md
7. docs/deployment.md
8. docs/operations.md

## Status

Pre-implementation. Docs drive the build - code phases land against these
contracts.
