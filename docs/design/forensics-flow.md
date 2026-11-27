# Design - Forensics Flow

**Status:** draft

    POST /forensics/decode  (multipart file)
            |
            v
    [nyaraka-web] hash file - store as evidence/<sha256>.pdf - audit("DECODE_QUEUE")
            |
            v
    [nyaraka-web] enqueue -> Celery queue "nyaraka.decoding"
            |
            v
    [nyaraka-decode]:
       1. for method in registry.all_methods():
            payload = method.extract(evidence_path)
            if payload and crypto.verify(payload): break
       2. dist = db.lookup_by_payload(payload)
       3. report = { recipient, dist_id, signed_timestamp, confidence }
       4. db.insert(evidence, report=report, matched_distribution_id=dist.id)
       5. audit.write("DECODE", evidence_id)
            |
            v
    Client polls GET /forensics/evidence/<id> -> report

## Confidence rules

| Signal | Confidence |
|--------|-----------|
| payload verifies + exact row match | high |
| payload verifies + multiple candidate rows (collision) | medium |
| partial payload recovered | low |
| no payload | none |

## Method trial order

1. Try the method recorded in the candidate distribution row (fast path)
2. Fall back to iterating all_methods() in registration order
3. If multiple methods succeed with different payloads, prefer highest confidence

## Evidence handling

- Evidence file is stored immediately, before decode runs.
- Evidence is never overwritten; re-submission with same sha256 reuses row.
- Evidence deletion only via flask nyaraka purge-evidence (retention policy).
