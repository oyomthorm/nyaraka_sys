# Nyaraka Architecture

**Status:** draft

## 1. Layered view

    +----------------------------------------------------------------+
    |              NYARAKA - PRESENTATION LAYER                      |
    |   Admin Console (upload, distribute, investigate) | REST API   |
    +------------------------------+---------------------------------+
                                   |  HTTPS / JWT
    +------------------------------v---------------------------------+
    |              NYARAKA - CONTROL PLANE  (Flask)                  |
    |   Auth / Documents / Recipients / Distribution / Forensics     |
    |   Middleware: RBAC / Rate Limiter / Audit Logger / Validators  |
    +------+----------------------+-----------------------+----------+
           |                      |                       |
    +------v------+      +--------v--------+      +-------v----------+
    | PostgreSQL  |      |  Redis (Broker) |      |  Nyaraka Storage |
    | (Ledger)    |      |  + Result Cache |      |  (Local / S3)    |
    +-------------+      +--------+--------+      +-------^----------+
                                 | enqueue              | read/write
                       +---------v----------+           |
                       | NYARAKA DATA PLANE |           |
                       |  Celery Workers    +-----------+
                       |  nyaraka-mark      |
                       |  nyaraka-decode    +-->+----------------------+
                       +--------------------+   | Nyaraka Watermark    |
                                                | Engine (embed/extract)|
                                                +----------------------+

## 2. Components

| Component | Tech | Responsibility |
|-----------|------|----------------|
| nyaraka-web | Flask + Gunicorn | Control plane: API, auth, orchestration |
| nyaraka-mark | Celery worker | Embeds per-recipient fingerprints |
| nyaraka-decode | Celery worker | Extracts fingerprints from leaked files |
| nyaraka-db | PostgreSQL 16 | Traceability ledger (append-only audit) |
| nyaraka-redis | Redis 7 | Task broker + result cache |
| nyaraka-flower | Flower | Celery task monitoring |
| nyaraka-gateway | Nginx | TLS termination + reverse proxy |
| nyaraka-storage | Volume / MinIO | Master, distributed, evidence files |

## 3. Data flows

- Distribution (embedding) - see docs/design/distribution-flow.md
- Leak investigation (extraction) - see docs/design/forensics-flow.md

## 4. Design principles

1. Control plane never embeds. Only nyaraka-mark touches the master key.
2. Masters never leave admin scope. No recipient-facing route serves them.
3. Ledger is the evidence. Every distribution writes a signed, hash-chained row.
4. Engine is swappable. nyaraka_engine.registry allows algorithm evolution
   without touching Flask or Celery code.
5. Async by default. Watermarking of large PDFs must not block HTTP.

## 5. Out of scope (v1)

- Native mobile clients
- Real-time collaboration
- OCR of scanned leaks (planned for v2)
