# Changelog

All notable changes. Format: Keep a Changelog, versioning: SemVer.

## [Unreleased]

### Batch 8e - `aegis_freq` real implementation (sessions 7a-7d)

Real frequency-domain (kerning-based) watermark. Replaces the stub.

Method:
- 76-byte payload -> 608 bits -> 3x repetition -> 1824 code bits
- bit[i] -> glyph[i] on page 1 in content-stream order
- bit=0 -> +0.15pt shift right; bit=1 -> -0.15pt shift left
- implemented via TJ kerning offsets (x-only) in the content stream
- decode: walk kerning, recover sign per glyph, majority vote per 3

New modules:
- `nyaraka_engine/methods/_pdf_stream.py` - PDF content-stream parser:
  tokenize, find Td/TD/Tm, find TJ arrays, build perturbations
- `nyaraka_engine/methods/aegis_freq.py` - embed + extract

Design notes:
- "Hadamard [N, k] with N=3*608" in the original design doc is plain
  3x repetition (no classical Hadamard matrix involved)
- kerning is subtractive in PDF: positive number shifts cursor LEFT
- page 1 must have >= 1824 glyphs (else ValueError with hint to use
  pymupdf_text_ocr)
- extract uses first span's font size for eps unit conversion

Tests: smoke_pdf_stream.py (5 assertions), smoke_aegis_freq.py (embed
direction 1824/1824 + extract roundtrip + re-save + unmarked),
smoke_e2e_aegis.py (12-step in-process e2e), _prod_aegis_e2e.py (HTTPS).

Limitations (v0.2 targets):
- Crop survival: 3x repetition doesn't interleave copies across page -
  losing >50% of glyphs kills majority vote. Real Hadamard or
  spread-across-page would help.
- Pre-existing kerning in source PDFs: ignored (works for clean PDFs).
- Mixed fonts: uses first span's font size globally.
- Mild re-render not tested (re-save works).

### Batch 8d — `pymupdf_text_ocr` method (visible text, print-scan resilient)

- New engine method `pymupdf_text_ocr` — closes the analog hole for text-based marks.
- Embeds 152-char hex payload as **visible** text at page 1 bottom-left
  (8pt Courier, dark gray, ~2 lines).
- `extract()`: direct text extraction (fast path) then **OCR fallback**
  via `pytesseract` for print+scan documents.
- Requires `pytesseract==0.3.13` + system `tesseract-ocr` binary
  (added to Dockerfile).
- `detectable_by_recipient = True` — T2 accepted as tradeoff for scan resilience.
- Registry now has **5 methods**: dct_page_image, pymupdf_text, pymupdf_text_ocr,
  aegis_freq (stub), homoglyph.
- `tests/smoke_pymupdf_text_ocr.py` — direct extract + simulated scan (OCR).

Tradeoff:
- vs `pymupdf_text`: visible mark (T2 fails) but print+scan survives via OCR
- vs `dct_page_image`: text-searchable (page 1 not image) but not covert
- Fills the "text-searchable + print-scan-surviving" niche

### Batch 8c — Prometheus /metrics endpoint

- New blueprint `nyaraka/blueprints/metrics.py` — `GET /metrics` (admin JWT).
  Prometheus text exposition format, content-type `text/plain; version=0.0.4`.
- Exposed metrics (DB-derived gauges, queried fresh per scrape):
  - `nyaraka_documents_total` — total documents
  - `nyaraka_recipients_total` — total recipients
  - `nyaraka_distributions_total{status=pending|done|failed}`
  - `nyaraka_evidence_total{confidence=high|medium|low|none}`
  - `nyaraka_audit_chain_ok` — 1 if audit chain intact, 0 if broken
- No per-worker request counters yet — DB-derived gauges give consistent values
  across multi-worker gunicorn without needing `PROMETHEUS_MULTIPROC_DIR`.
- Dependency added: `prometheus_client==0.21.1`.

### Batch 8b — Celery Beat (scheduled jobs)

- New service `nyaraka-beat` (celery beat scheduler).
- New module `nyaraka_worker/tasks/periodic.py` with two idempotent tasks:
  - `nyaraka.verify_audit_chain` — 02:00 UTC nightly. Walks the audit
    hash chain, logs + returns `{ok, broken_row_id}`. No audit row written
    on failure (writing mutates the broken chain).
  - `nyaraka.purge_old_evidence` — 03:00 UTC nightly. Deletes `Evidence`
    rows and `distributed/` files older than 2 years (days=730). Writes
    one `EVIDENCE_PURGED` audit row with counts. Retention per
    `database-schema.md` §8. `documents`, `distributions`, `audit_log`
    untouched (indefinite).
- `celery_app.conf.beat_schedule` defines both entries.
- Both workers (`mark` + `decode`) consume from the default `celery` queue
  — either one can pick up periodic tasks.
- `docker-compose.prod.yml`: `nyaraka-beat` joins the stack (8 services total).

### Batch 8a — prod stack validation (container e2e)

First full end-to-end validation of the containerized prod stack:
docker-compose.prod.yml + nginx TLS + Redis broker.

Findings and fixes:

- **Security boundary (finding 10).** `distribution.py` called
  `fingerprint.build()` during `POST /distribute`, requiring
  `NYARAKA_MASTER_KEY` in `nyaraka-web`. Contradicted `security.md` §3
  (web must never have the key). Design docs (architecture.md §4.1,
  distribution-flow.md, watermarking.md §5) all said the *worker* builds
  it — code did the opposite. Fixed: web creates `Distribution` rows with
  `pending:<rid>:<did>` placeholder; `mark` worker builds the real payload
  in-process (with the key) and overwrites the placeholder.
  **§3 is now code-enforced** — `nyaraka-web` no longer has a code path
  to `fingerprint.build()`.
- **Broker config (finding 11).** `celery_app.py` hardcoded
  `filesystem://` broker even in prod, ignoring `REDIS_URL`. Fixed:
  `NYARAKA_CELERY_BROKER` env var switches broker; dev uses filesystem
  (per deployment.md §1), prod uses Redis.
- **Redis dependency (finding 12).** `redis-py 5.2.1` incompatible with
  kombu 5.7.0's Redis transport (`VersionMismatch` on worker start).
  Pinned to `redis==6.1.0`.
- **Storage isolation (finding 13).** `storage/` is per-container
  filesystem. Web uploaded a master to its own container layer; mark
  worker's lookup read its own (empty) `storage/` → `master missing`.
  Fixed: shared named volume `nyaraka_storage` mounted at `/app/storage`
  in web, mark, decode.
- **Volume ownership (finding 14).** Newly created `nyaraka_storage` was
  root-owned because Docker only copies image content into a named volume
  if the directory exists in the image with proper ownership. Web got
  `PermissionError` on `POST /documents` → 500. Fixed: Dockerfile
  pre-creates `/app/storage/{masters,distributed,evidence}` and chowns
  them to `nyaraka` before the `USER` switch.
- **Port conflict.** Host port 5000 was occupied by another service. Moved
  all Nyaraka port references to 5050 (gunicorn, nginx, compose, Dockerfile,
  dev-env.ps1, docs).
- **nginx DNS cache after partial recreate.** `up --force-recreate` with a
  subset of services left nginx resolving a stale web container IP → 502.
  Full `down` + `up` recreates the gateway with fresh DNS. Now documented.
- **MASTER_KEY isolation verification.** The earlier `sh -c 'test -n "$VAR"'`
  test gave false positives because `dev-env.ps1` sets the variable in the
  host shell. Authoritative check is `docker inspect <container> --format
  '{{json .Config.Env}}'`. Documented in security.md §3.

Validated end-to-end: `/auth/login` → upload → recipients → distribute
(`dct_page_image`) → Redis dispatch → mark worker (builds payload with key)
→ download → T2 (page 1 text empty) → `/forensics/decode` → confidence=high
→ matched recipient.

Test: `tests/smoke_prod_e2e.py` — full flow via HTTPS gateway.


### Added

- `dct_page_image` - covert 8x8 DCT frequency-domain watermark (closes T2)
  - Renders page 1 at 200 DPI, embeds 608-bit payload via DCT coefficient sign
  - REPETITION=5 majority vote, DELTA=10 for robustness
  - Page 1 becomes image-only: text extractors see zero bytes, no visual anomaly
  - Survives PDF re-save, high-quality JPEG, mild crop
  - Requires scipy + Pillow
- Documentation tree (docs/) - architecture, schema, watermarking,
  API, security, deployment, operations, glossary, contributing.

### Changed

- Registry order: dct_page_image, pymupdf_text, aegis_freq (stub), homoglyph
- `aegis_freq` documented as v0.2 stub (raises NotImplementedError)

### Security

- T2 (recipient detects marking) closed by dct_page_image for covert path

## [0.1.0] - 2026-11-29

### Added

- Flask control plane with auth, upload, distribute, forensics routes
- Celery workers: nyaraka-mark, nyaraka-decode
- Engine: pymupdf_text, homoglyph (aegis_freq stub)
- Append-only audit log with hash chain
- Docker Compose dev + prod stacks
- Rate limiter, RBAC, JWT auth

## [0.2.0] - TBD

### Planned

- Coded fingerprints (Tardos / ECC) for collusion resistance
- S3/MinIO storage backend GA

## [0.3.0] - TBD

### Planned

- Multi-tenant isolation
- HSM integration for master key
- Kubernetes manifests
