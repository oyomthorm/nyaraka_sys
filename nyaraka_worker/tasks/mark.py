"""Mark a single distribution: embed fingerprint, write watermarked copy."""
from __future__ import annotations

from nyaraka_worker.celery_app import celery_app


def _make_app():
    from nyaraka.app import create_app
    return create_app()


@celery_app.task(bind=True, name="nyaraka.mark_distribution", max_retries=0)
def mark_distribution(self, distribution_id):
    app = _make_app()
    with app.app_context():
        return _mark_impl(distribution_id)


def _mark_impl(distribution_id):
    import shutil
    import tempfile
    from datetime import datetime, timezone
    from pathlib import Path

    from nyaraka.extensions import db
    from nyaraka.models import Distribution, Document
    from nyaraka.services import ledger, storage
    from nyaraka.utils.hashing import sha256_bytes
    from nyaraka_engine.registry import get_method

    dist = db.session.get(Distribution, distribution_id)
    if dist is None:
        return {"ok": False, "error": "distribution_not_found", "id": str(distribution_id)}
    if dist.status == "done":
        return {"ok": True, "skipped": "already_done", "id": str(distribution_id)}

    tmpdir = tempfile.mkdtemp(prefix="nyaraka_mark_")
    try:
        payload = bytes.fromhex(dist.fingerprint_payload)
        doc = db.session.get(Document, dist.document_id)
        if doc is None:
            raise RuntimeError("document_missing")
        pdf_bytes = storage.get_bytes(doc.storage_uri)
        method = get_method(dist.marking_method)

        src_path = str(Path(tmpdir) / "source.pdf")
        out_path = str(Path(tmpdir) / "out.pdf")
        with open(src_path, "wb") as f:
            f.write(pdf_bytes)
        method.embed(src_path, payload, out_path)
        out_bytes = Path(out_path).read_bytes()

        uri, digest = storage.put("distributed", out_bytes)

        dist.watermarked_uri = uri
        dist.watermarked_hash = digest
        dist.status = "done"
        dist.error_message = None
        now = datetime.now(timezone.utc)
        dist.distributed_at = now
        dist.signed_timestamp = now.isoformat()
        db.session.flush()

        ledger.write_audit(
            "DISTRIBUTED",
            actor_id=doc.uploaded_by,
            target_type="distribution",
            target_id=dist.id,
            metadata={
                "document_id": str(dist.document_id),
                "recipient_id": str(dist.recipient_id),
                "watermarked_hash": digest,
                "marking_method": dist.marking_method,
            },
        )
        db.session.commit()
        return {"ok": True, "id": str(distribution_id), "watermarked_uri": uri}
    except Exception as exc:
        db.session.rollback()
        try:
            dist = db.session.get(Distribution, distribution_id)
            if dist is not None:
                dist.status = "failed"
                dist.error_message = str(exc)[:500]
                db.session.commit()
        except Exception:
            db.session.rollback()
        try:
            ledger.write_audit(
                "DISTRIBUTE_FAILED",
                target_type="distribution",
                target_id=distribution_id,
                metadata={"error": str(exc)[:500]},
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
        return {"ok": False, "id": str(distribution_id), "error": str(exc)}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

