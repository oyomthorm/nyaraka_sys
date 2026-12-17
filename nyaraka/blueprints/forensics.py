import os
from uuid import UUID

from flask import Blueprint, jsonify, request

from nyaraka.extensions import db, limiter
from nyaraka.middleware.rbac import current_actor_id, require_role
from nyaraka.models.distribution import Distribution
from nyaraka.models.evidence import Evidence
from nyaraka.models.recipient import Recipient
from nyaraka.services import ledger, storage
from nyaraka.services.errors import error_response

bp = Blueprint("forensics", __name__, url_prefix="/forensics")


def _evidence_repr(e: Evidence) -> dict:
    out = {
        "evidence_id": str(e.id),
        "storage_uri": e.storage_uri,
        "confidence": e.confidence,
        "status": "done" if e.confidence is not None else "pending",
        "report": e.report,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }
    if e.matched_distribution_id:
        out["matched_distribution_id"] = str(e.matched_distribution_id)
        dist = db.session.get(Distribution, e.matched_distribution_id)
        if dist:
            r = db.session.get(Recipient, dist.recipient_id)
            if r:
                out["matched_recipient"] = {
                    "id": str(r.id),
                    "name": r.name,
                    "email": r.email,
                }
    return out


@bp.post("/decode")
@require_role("admin", "auditor")
@limiter.limit("20 per minute")
def submit_evidence():
    if "file" not in request.files:
        return error_response(
            "NO_FILE", "multipart field 'file' is required", 400
        )
    f = request.files["file"]
    if not f.filename:
        return error_response(
            "EMPTY_FILENAME", "uploaded file has no filename", 400
        )
    data = f.read()
    if not data:
        return error_response("EMPTY_FILE", "uploaded file is empty", 400)

    uri, sha = storage.put("evidence", data)

    existing = db.session.execute(
        db.select(Evidence).where(Evidence.storage_uri == uri)
    ).scalar_one_or_none()
    if existing:
        if existing.confidence is None and os.environ.get(
            "NYARAKA_ASYNC_JOBS", "1"
        ) == "1":
            from nyaraka.services import task_dispatch
            task_dispatch.enqueue_decode(str(existing.id))
        return jsonify(_evidence_repr(existing)), 202

    actor = current_actor_id()
    evidence = Evidence(storage_uri=uri, submitted_by=actor)
    db.session.add(evidence)
    db.session.flush()

    ledger.write_audit(
        "DECODE_QUEUED",
        actor_id=actor,
        target_type="evidence",
        target_id=evidence.id,
        metadata={
            "sha256": sha,
            "filename": f.filename,
            "size": len(data),
        },
    )
    db.session.commit()

    if os.environ.get("NYARAKA_ASYNC_JOBS", "1") == "1":
        from nyaraka.services import task_dispatch
        task_dispatch.enqueue_decode(str(evidence.id))

    return jsonify(_evidence_repr(evidence)), 202


@bp.get("/evidence/<uuid:evidence_id>")
@require_role("admin", "auditor")
def get_evidence(evidence_id: UUID):
    e = db.session.get(Evidence, evidence_id)
    if not e:
        return error_response(
            "EVIDENCE_NOT_FOUND", f"evidence {evidence_id} not found", 404
        )
    return jsonify(_evidence_repr(e)), 200
