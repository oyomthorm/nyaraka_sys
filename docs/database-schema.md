# Database Schema

**Status:** draft

All timestamps UTC. All PKs UUIDs unless noted. `audit_log` is append-only
(no UPDATE/DELETE grants at the DB role level).

## 1. users

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| email | text UNIQUE NOT NULL | login identity |
| password_hash | text NOT NULL | argon2id |
| role | text NOT NULL | admin, auditor |
| created_at | timestamptz NOT NULL DEFAULT now() | |

## 2. documents

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| filename | text NOT NULL | original filename |
| storage_uri | text NOT NULL | masters/<sha256>.pdf |
| original_hash | text NOT NULL | sha256 of master |
| uploaded_by | uuid REFERENCES users(id) | |
| created_at | timestamptz NOT NULL DEFAULT now() | |

## 3. recipients

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| name | text NOT NULL | |
| email | text UNIQUE NOT NULL | |
| created_at | timestamptz NOT NULL DEFAULT now() | |

## 4. distributions - THE TRACE LEDGER

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| document_id | uuid REFERENCES documents(id) NOT NULL | |
| recipient_id | uuid REFERENCES recipients(id) NOT NULL | |
| fingerprint_payload | text NOT NULL | signed blob, unique per row |
| marking_method | text NOT NULL | aegis_freq, pymupdf_text |
| watermarked_uri | text | distributed/<sha256>.pdf |
| watermarked_hash | text | sha256 of distributed file |
| status | text NOT NULL DEFAULT 'pending' | pending, done, failed |
| error_message | text | populated on failure |
| signed_timestamp | timestamptz | TSA / server-signed time |
| distributed_at | timestamptz | when status became done |
| created_at | timestamptz NOT NULL DEFAULT now() | |

**Uniqueness guarantee:** (document_id, recipient_id) - one active copy per
recipient per document.

## 5. audit_log - append-only

| Column | Type | Notes |
|--------|------|-------|
| id | bigserial PK | monotonic |
| actor_id | uuid | null for system actions |
| action | text NOT NULL | UPLOAD, DISTRIBUTE, DOWNLOAD, DECODE |
| target_type | text | document, recipient, distribution, evidence |
| target_id | uuid | |
| metadata | jsonb | free-form per action |
| prev_hash | text | hash of previous row |
| row_hash | text NOT NULL | see hash-chain formula below |
| created_at | timestamptz NOT NULL DEFAULT now() | |

Hash-chain formula:

    row_hash[n] = sha256( prev_hash[n] || canonical_json(row[n]) )

## 6. evidence (leaked files submitted for decode)

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| storage_uri | text NOT NULL | evidence/<sha256>.pdf |
| submitted_by | uuid REFERENCES users(id) | |
| matched_distribution_id | uuid REFERENCES distributions(id) | nullable |
| confidence | text | high, medium, low, none |
| report | jsonb | full attribution report |
| created_at | timestamptz NOT NULL DEFAULT now() | |

## 7. Indexes

    CREATE INDEX ix_dist_doc          ON distributions(document_id);
    CREATE INDEX ix_dist_recipient    ON distributions(recipient_id);
    CREATE INDEX ix_dist_fingerprint  ON distributions(fingerprint_payload);
    CREATE INDEX ix_audit_target      ON audit_log(target_type, target_id);
    CREATE INDEX ix_evidence_matched  ON evidence(matched_distribution_id);

## 8. Retention

| Table | Retention | Rule |
|-------|-----------|------|
| documents | indefinite | masters never auto-deleted |
| distributions | indefinite | ledger is evidence |
| audit_log | indefinite | append-only |
| evidence | 2 years | purge after investigation closes |
| distributed files | 2 years | matches evidence retention |

## 9. Covertness metadata

`distributions.marking_method` identifies which engine method was used.
The engine registry (nyaraka_engine.registry) declares each method as
covert or detectable (see docs/watermarking.md 3). Distribution requests
that set `require_covert=true` are rejected with `COVERTNESS_REQUIRED`
when the requested method is not covert.

No column changes are needed for covertness - it is a property of the
method, not of the distribution. The audit row for the DISTRIBUTE action
records the method name so leak investigations can reason about it after
the fact.
