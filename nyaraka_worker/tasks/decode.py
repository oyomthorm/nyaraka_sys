"""Decode an evidence file: find the embedded fingerprint, attribute recipient."""
from __future__ import annotations

from nyaraka_worker.celery_app import celery_app


def _make_app():
    from nyaraka.app import create_app
    return create_app()


@celery_app.task(bind=True, name="nyaraka.decode_evidence", max_retries=0)
def decode_evidence(self, evidence_id):
    app = _make_app()
    with app.app_context():
        return _decode_impl(evidence_id)


_CANDIDATE_METHODS = ("pymupdf_text", "aegis_freq", "homoglyph")


def _iter_methods():
    from nyaraka_engine.registry import get_method
    out = []
    for name in _CANDIDATE_METHODS:
        try:
            out.append(get_method(name))
        except Exception:
            continue
    return out


def _lookup_distribution(parsed):
    from nyaraka.extensions import db
    from nyaraka.models import Distribution

    try:
        return db.session.query(Distribution).filter_by(
            document_id=parsed.document_id,
            recipient_id=parsed.recipient_id,
        ).first()
    except Exception:
        db.session.rollback()
    try:
        return db.session.query(Distribution).filter_by(
            document_id=str(parsed.document_id),
            recipient_id=str(parsed.recipient_id),
        ).first()
    except Exception:
        db.session.rollback()
        return None


def _decode_impl(evidence_id):
    import shutil
    import tempfile
    from pathlib import Path

    from nyaraka.extensions import db
    from nyaraka.models import Document, Evidence
    from nyaraka.services import fingerprint, ledger, storage

    ev = db.session.get(Evidence, evidence_id)
    if ev is None:
        return {"ok": False, "error": "evidence_not_found", "id": str(evidence_id)}

    try:
        data = storage.get_bytes(ev.storage_uri)
    except Exception as exc:
        ev.report = {"error": "storage_read: " + str(exc)[:300]}
        db.session.commit()
        return {"ok": False, "id": str(evidence_id), "error": str(exc)}

    tmpdir = tempfile.mkdtemp(prefix="nyaraka_decode_")
    tmp_path = str(Path(tmpdir) / "evidence.pdf")
    with open(tmp_path, "wb") as f:
        f.write(data)

    tried = []
    match = None
    matched_parsed = None
    try:
        for method in _iter_methods():
            name = getattr(method, "name", type(method).__name__)
            tried.append(name)
            try:
                raw = method.extract(tmp_path)
            except Exception as exc:
                tried.append(name + ":err:" + str(exc)[:120])
                continue
            if raw is None:
                continue
            try:
                parsed = fingerprint.parse(raw)
            except Exception:
                continue
            if parsed is None:
                continue
            dist = _lookup_distribution(parsed)
            if dist is not None:
                match = dist
                matched_parsed = parsed
                break
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    if match is not None:
        conf = "none"
        orig_hash = None
        if match.document_id is not None:
            _doc = db.session.get(Document, match.document_id)
            if _doc is not None:
                orig_hash = _doc.original_hash
        if orig_hash:
            try:
                expected = bytes.fromhex(orig_hash)[:8]
                conf = "high" if matched_parsed.doc_hash_prefix == expected else "low"
            except Exception:
                conf = "low"
        ev.matched_distribution_id = match.id
        ev.confidence = conf
        ev.report = {
            "matched": True,
            "marking_method": match.marking_method,
            "recipient_id": str(match.recipient_id),
            "document_id": str(match.document_id),
            "methods_tried": tried,
        }
        db.session.commit()
        try:
            ledger.write_audit(
                "DECODE",
                target_type="evidence",
                target_id=ev.id,
                metadata={
                    "matched_distribution_id": str(match.id),
                    "confidence": conf,
                    "recipient_id": str(match.recipient_id),
                    "document_id": str(match.document_id),
                },
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
        return {"ok": True, "id": str(evidence_id), "matched": True, "confidence": conf}

    ev.matched_distribution_id = None
    ev.confidence = "none"
    ev.report = {"matched": False, "methods_tried": tried}
    db.session.commit()
    try:
        ledger.write_audit(
            "DECODE",
            target_type="evidence",
            target_id=ev.id,
            metadata={"matched": False, "confidence": "none", "methods_tried": tried},
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
    return {"ok": True, "id": str(evidence_id), "matched": False, "confidence": "none"}

