import os
from uuid import UUID

from flask import Blueprint, jsonify, request, send_file

from nyaraka.extensions import db
from nyaraka.middleware.rbac import current_actor_id, require_role
from nyaraka.models.distribution import Distribution
from nyaraka.models.document import Document
from nyaraka.models.recipient import Recipient
from nyaraka.services import fingerprint, ledger, storage
from nyaraka.services.errors import error_response
from nyaraka_engine.registry import get_method

bp = Blueprint("distribution", __name__)


def _dist_repr(d: Distribution, recipient: Recipient | None = None) -> dict:
    out = {
        "id": str(d.id),
        "document_id": str(d.document_id),
        "recipient_id": str(d.recipient_id),
        "marking_method": d.marking_method,
        "status": d.status,
        "watermarked_hash": d.watermarked_hash,
        "distributed_at": d.distributed_at.isoformat() if d.distributed_at else None,
        "error_message": d.error_message,
    }
    if recipient:
        out["recipient"] = {
            "id": str(recipient.id),
            "name": recipient.name,
            "email": recipient.email,
        }
    return out


@bp.post("/documents/<uuid:doc_id>/distribute")
@require_role("admin")
def distribute(doc_id: UUID):
    doc = db.session.get(Document, doc_id)
    if not doc:
        return error_response(
            "DOCUMENT_NOT_FOUND", f"document {doc_id} not found", 404
        )

    body = request.get_json(silent=True) or {}
    recipient_ids = body.get("recipient_ids")
    if not isinstance(recipient_ids, list) or not recipient_ids:
        return error_response(
            "INVALID_INPUT", "recipient_ids must be a non-empty list", 400
        )

    method_name = body.get("method", "pymupdf_text")
    require_covert = bool(body.get("require_covert", False))

    try:
        method = get_method(method_name)
    except KeyError:
        return error_response(
            "UNKNOWN_METHOD", f"method {method_name} is not registered", 400
        )

    if require_covert and method.detectable_by_recipient:
        msg = f"method {method_name} is detectable by recipient; choose a covert method"
        return error_response(
            "COVERTNESS_REQUIRED", msg, 400,
            details={"method": method_name},
        )

    try:
        uuids = [UUID(str(x)) for x in recipient_ids]
    except (ValueError, TypeError):
        return error_response(
            "INVALID_INPUT", "recipient_ids must be valid UUIDs", 400
        )

    recipients = db.session.execute(
        db.select(Recipient).where(Recipient.id.in_(uuids))
    ).scalars().all()
    found = {r.id for r in recipients}
    missing = [str(u) for u in uuids if u not in found]
    if missing:
        return error_response(
            "RECIPIENTS_NOT_FOUND", "some recipients do not exist", 404,
            details={"missing": missing},
        )

    existing = db.session.execute(
        db.select(Distribution.recipient_id).where(
            Distribution.document_id == doc_id,
            Distribution.recipient_id.in_(uuids),
        )
    ).scalars().all()
    if existing:
        return error_response(
            "ALREADY_DISTRIBUTED",
            "some recipients already have a distribution for this document",
            409,
            details={"already_distributed": [str(r) for r in existing]},
        )

    actor = current_actor_id()
    created: list[Distribution] = []
    for r in recipients:
        # Placeholder - worker replaces with real AEAD-built payload.
        # See docs/design/distribution-flow.md step 1 and security.md section 3:
        # web must never hold NYARAKA_MASTER_KEY.
        placeholder = f"pending:{r.id}:{doc.id}"
        dist = Distribution(
            document_id=doc.id,
            recipient_id=r.id,
            fingerprint_payload=placeholder,
            marking_method=method_name,
            status="pending",
        )
        db.session.add(dist)
        created.append(dist)

    db.session.flush()
    for d in created:
        ledger.write_audit(
            "DISTRIBUTE_QUEUED",
            actor_id=actor,
            target_type="distribution",
            target_id=d.id,
            metadata={
                "document_id": str(doc.id),
                "recipient_id": str(d.recipient_id),
                "method": method_name,
                "require_covert": require_covert,
            },
        )
    db.session.commit()

    if os.environ.get("NYARAKA_ASYNC_JOBS", "1") == "1":
        from nyaraka.services import task_dispatch
        task_dispatch.enqueue_mark([str(d.id) for d in created])

    return jsonify({
        "queued": len(created),
        "distribution_ids": [str(d.id) for d in created],
    }), 202


@bp.get("/documents/<uuid:doc_id>/distributions")
@require_role("admin", "auditor")
def list_distributions(doc_id: UUID):
    doc = db.session.get(Document, doc_id)
    if not doc:
        return error_response(
            "DOCUMENT_NOT_FOUND", f"document {doc_id} not found", 404
        )

    rows = db.session.execute(
        db.select(Distribution, Recipient)
        .join(Recipient, Recipient.id == Distribution.recipient_id)
        .where(Distribution.document_id == doc_id)
        .order_by(Distribution.created_at.asc())
    ).all()
    return jsonify([_dist_repr(d, r) for d, r in rows]), 200


@bp.get("/download/<uuid:distribution_id>")
@require_role("admin", "auditor")
def download(distribution_id: UUID):
    d = db.session.get(Distribution, distribution_id)
    if not d:
        return error_response(
            "DISTRIBUTION_NOT_FOUND", f"distribution {distribution_id} not found", 404
        )
    if d.status != "done":
        return error_response(
            "NOT_READY",
            f"distribution is not ready (status={d.status})",
            409,
            details={"status": d.status},
        )
    if not d.watermarked_uri or not storage.exists(d.watermarked_uri):
        return error_response(
            "FILE_MISSING", "watermarked file is missing from storage", 500
        )
    return send_file(
        storage.path_of(d.watermarked_uri),
        as_attachment=True,
        download_name=f"nyaraka-{d.id}.pdf",
    )
