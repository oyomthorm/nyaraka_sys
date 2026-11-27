# Design - Distribution Flow

**Status:** draft

    POST /documents/<id>/distribute
            |
            v
    [nyaraka-web] validate recipients - create Distribution rows (pending)
            |
            v
    [nyaraka-web] task_dispatch -> Celery queue "nyaraka.marking"
            |
            v
    [nyaraka-mark] for each recipient:
       1. fingerprint.build(recipient_id, document_id) -> signed payload
       2. method.embed(master, payload) -> tmp file
       3. storage.put("distributed", sha256, tmp) -> watermarked_uri
       4. ledger.update(status=done, watermarked_hash, signed_timestamp)
       5. audit.write("DISTRIBUTE", distribution_id)
            |
            v
    Recipient downloads unique copy via GET /download/<distribution_id>

## Open questions

- Signed timestamp: local server clock vs external TSA? (v1: local + comment)
- Failure semantics: retry N times, then failed - notify admin? (yes, v1)
- Concurrency: how many parallel PDFs per worker? (v1: 2)

## Failure handling

| Stage | On failure |
|-------|------------|
| validation | return 400, no rows created |
| task enqueue | return 500, rollback pending rows |
| embed | mark failed, store error_message, retry up to 3 |
| storage put | retry, then mark failed |
| ledger update | retry, then mark failed, alert admin |
