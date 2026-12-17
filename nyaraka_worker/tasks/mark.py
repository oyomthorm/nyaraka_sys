"""Mark task: embed fingerprint into a distribution's master document."""
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from nyaraka.extensions import db
from nyaraka.models.distribution import Distribution
from nyaraka.models.document import Document
from nyaraka.services import fingerprint, ledger, storage
from nyaraka_worker.celery_app import celery_app
from nyaraka_worker.runtime import get_flask_app
from nyaraka_engine.registry import get_method


@celery_app.task(name="nyaraka.mark_distribution", bind=True)
def mark_distribution(self, distribution_id: str) -> dict:
    """Embed the fingerprint payload into the master document.

    Idempotent: if status is already "done", returns immediately.
    Failures set status="failed" + error_message and write an audit row.
    """
    app = get_flask_app()
    with app.app_context():
        dist = db.session.get(Distribution, distribution_id)
        if dist is None:
            return {"status": "error", "error": "distribution not found"}

        if dist.status == "done":
            return {
                "status": "done",
                "watermarked_uri": dist.watermarked_uri,
                "watermarked_hash": dist.watermarked_hash,
                "idempotent": True,
            }

        doc = db.session.get(Document, dist.document_id)
        if doc is None:
            return _fail(distribution_id, "document not found")

        master_path = storage.path_of(doc.storage_uri)
        if not master_path.is_file():
            return _fail(distribution_id, f"master missing: {doc.storage_uri}")

        try:
            method = get_method(dist.marking_method)
        except KeyError:
            return _fail(distribution_id, f"unknown method: {dist.marking_method}")

        # Worker-side fingerprint.build. Web creates rows with a placeholder
        # (see distribution.py and security.md section 3: web must never
        # hold NYARAKA_MASTER_KEY).
        if dist.fingerprint_payload.startswith("pending:"):
            payload_bytes = fingerprint.build(
                recipient_id=dist.recipient_id,
                document_id=dist.document_id,
                doc_hash=doc.original_hash,
            )
            dist.fingerprint_payload = payload_bytes.hex()
        else:
            try:
                payload_bytes = bytes.fromhex(dist.fingerprint_payload)
            except ValueError:
                return _fail(distribution_id, "stored payload is not hex")

        tmp_out: str | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
                tmp_out = tf.name

            method.embed(str(master_path), payload_bytes, tmp_out)
            out_bytes = Path(tmp_out).read_bytes()
            uri, sha = storage.put("distributed", out_bytes)

            dist.status = "done"
            dist.watermarked_uri = uri
            dist.watermarked_hash = sha
            dist.distributed_at = datetime.now(timezone.utc)
            dist.error_message = None

            parsed = fingerprint.parse(payload_bytes)
            if parsed is not None:
                dist.signed_timestamp = datetime.fromtimestamp(
                    parsed.signed_ts, tz=timezone.utc
                )

            ledger.write_audit(
                "DISTRIBUTED",
                actor_id=None,
                target_type="distribution",
                target_id=dist.id,
                metadata={
                    "method": dist.marking_method,
                    "watermarked_hash": sha,
                    "size": len(out_bytes),
                },
            )
            db.session.commit()
            return {
                "status": "done",
                "distribution_id": str(dist.id),
                "watermarked_uri": uri,
                "watermarked_hash": sha,
            }
        except Exception as e:
            db.session.rollback()
            return _fail(distribution_id, str(e))
        finally:
            if tmp_out:
                Path(tmp_out).unlink(missing_ok=True)


def _fail(distribution_id: str, error: str) -> dict:
    dist = db.session.get(Distribution, distribution_id)
    if dist is None:
        return {"status": "failed", "error": error}
    dist.status = "failed"
    dist.error_message = error[:500]
    ledger.write_audit(
        "DISTRIBUTE_FAILED",
        actor_id=None,
        target_type="distribution",
        target_id=dist.id,
        metadata={"error": error[:500]},
    )
    db.session.commit()
    return {"status": "failed", "distribution_id": str(dist.id), "error": error}
