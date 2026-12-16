"""Decode task: extract a fingerprint from an evidence file and attribute."""
from nyaraka.extensions import db
from nyaraka.models.distribution import Distribution
from nyaraka.models.document import Document
from nyaraka.models.evidence import Evidence
from nyaraka.models.recipient import Recipient
from nyaraka.services import fingerprint, ledger, storage
from nyaraka_worker.celery_app import celery_app
from nyaraka_worker.runtime import get_flask_app
from nyaraka_engine.registry import all_methods


@celery_app.task(name="nyaraka.decode_evidence", bind=True)
def decode_evidence(self, evidence_id: str) -> dict:
    """Run every registered method against evidence and record the match.

    Always updates Evidence.confidence (including "none") and writes an
    audit row - decode attempts are auditable even on failure.
    """
    app = get_flask_app()
    with app.app_context():
        evidence = db.session.get(Evidence, evidence_id)
        if evidence is None:
            return {"confidence": "none", "error": "evidence not found"}

        evidence_path = storage.path_of(evidence.storage_uri)
        if not evidence_path.is_file():
            return _record(evidence_id, None, None, "none", {
                "error": "evidence file missing",
            })

        parsed = None
        matched_method: str | None = None
        tried: list[str] = []

        for method in all_methods():
            tried.append(method.name)
            try:
                raw = method.extract(str(evidence_path))
            except NotImplementedError:
                continue
            except Exception:
                continue
            if raw is None:
                continue
            p = fingerprint.parse(raw)
            if p is None:
                continue
            parsed = p
            matched_method = method.name
            break

        if parsed is None:
            return _record(
                evidence_id, None, None, "none",
                {"searched_methods": tried, "reason": "no matching payload"},
            )

        dist = db.session.execute(
            db.select(Distribution).where(
                Distribution.recipient_id == parsed.recipient_id,
                Distribution.document_id == parsed.document_id,
            )
        ).scalar_one_or_none()

        if dist is None:
            return _record(
                evidence_id, None, None, "none",
                {
                    "searched_methods": tried,
                    "reason": "payload valid but no distribution matches",
                    "method": matched_method,
                },
            )

        doc = db.session.get(Document, dist.document_id)
        expected_prefix = (
            bytes.fromhex(doc.original_hash)[:8] if doc else None
        )
        prefix_ok = (
            expected_prefix is not None
            and parsed.doc_hash_prefix == expected_prefix
        )
        confidence = "high" if prefix_ok else "low"

        recipient = db.session.get(Recipient, dist.recipient_id)
        report = {
            "method": matched_method,
            "recipient_id": str(dist.recipient_id),
            "recipient_email": recipient.email if recipient else None,
            "document_id": str(dist.document_id),
            "signed_ts": parsed.signed_ts,
            "doc_hash_prefix_matches": prefix_ok,
        }
        return _record(evidence_id, dist.id, recipient, confidence, report)


def _record(
    evidence_id: str,
    matched_distribution_id,
    recipient: Recipient | None,
    confidence: str,
    report: dict,
) -> dict:
    evidence = db.session.get(Evidence, evidence_id)
    if evidence is None:
        return {"confidence": confidence, "error": "evidence gone"}

    evidence.matched_distribution_id = matched_distribution_id
    evidence.confidence = confidence
    evidence.report = report

    ledger.write_audit(
        "DECODE",
        actor_id=None,
        target_type="evidence",
        target_id=evidence.id,
        metadata={
            "confidence": confidence,
            "matched_distribution_id": (
                str(matched_distribution_id) if matched_distribution_id else None
            ),
        },
    )
    db.session.commit()
    return {
        "evidence_id": str(evidence.id),
        "confidence": confidence,
        "matched_distribution_id": (
            str(matched_distribution_id) if matched_distribution_id else None
        ),
        "matched_recipient_email": recipient.email if recipient else None,
    }
