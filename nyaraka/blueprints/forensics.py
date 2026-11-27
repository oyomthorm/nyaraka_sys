"""Forensics blueprint -- submit evidence, retrieve decode result."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from nyaraka.extensions import db
from nyaraka.middleware.rbac import current_actor_id, require_role
from nyaraka.models import Evidence
from nyaraka.services import storage, task_dispatch
from nyaraka.services.errors import error_response
from nyaraka.utils.hashing import sha256_bytes

forensics_bp = Blueprint("forensics", __name__, url_prefix="/forensics")


@forensics_bp.post("/decode")
@require_role("admin", "auditor")
def decode():
    if "file" not in request.files:
        return error_response("MISSING_FILE", "multipart field file is required", 400)
    f = request.files["file"]
    data = f.read()
    if not data:
        return error_response("EMPTY_FILE", "uploaded file is empty", 400)
    uri, digest = storage.put("evidence", data)
    try:
        actor = current_actor_id()
    except Exception:
        actor = None
    ev = Evidence(
        storage_uri=uri,
        submitted_by=actor,
        report={"sha256": digest, "filename": f.filename, "size": len(data)},
    )
    db.session.add(ev)
    db.session.commit()
    task_dispatch.enqueue_decode(ev.id)
    return jsonify({"evidence_id": str(ev.id), "status": "queued"}), 202


@forensics_bp.get("/evidence/<evidence_id>")
@require_role("admin", "auditor")
def get_evidence(evidence_id):
    ev = db.session.get(Evidence, evidence_id)
    if ev is None:
        return error_response("NOT_FOUND", "evidence not found", 404)
    mid = ev.matched_distribution_id
    return jsonify({
        "evidence_id": str(ev.id),
        "storage_uri": ev.storage_uri,
        "matched_distribution_id": str(mid) if mid is not None else None,
        "confidence": ev.confidence,
        "report": ev.report,
    }), 200

