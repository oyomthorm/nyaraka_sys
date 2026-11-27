from uuid import UUID

from flask import Blueprint, jsonify, request

from nyaraka.extensions import db
from nyaraka.middleware.rbac import current_actor_id, require_role
from nyaraka.models.distribution import Distribution
from nyaraka.models.recipient import Recipient
from nyaraka.services import ledger
from nyaraka.services.errors import error_response

bp = Blueprint("recipients", __name__, url_prefix="/recipients")


def _recip_repr(r: Recipient) -> dict:
    return {
        "id": str(r.id),
        "name": r.name,
        "email": r.email,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@bp.post("")
@require_role("admin")
def create_recipient():
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    email = (body.get("email") or "").strip().lower()
    if not name or not email or "@" not in email:
        return error_response(
            "INVALID_INPUT", "name and a valid email are required", 400
        )

    existing = db.session.execute(
        db.select(Recipient).where(Recipient.email == email)
    ).scalar_one_or_none()
    if existing:
        return error_response(
            "RECIPIENT_EXISTS", f"recipient {email} already exists", 409
        )

    actor = current_actor_id()
    r = Recipient(name=name, email=email)
    db.session.add(r)
    db.session.flush()
    ledger.write_audit(
        "CREATE_RECIPIENT",
        actor_id=actor,
        target_type="recipient",
        target_id=r.id,
        metadata={"email": email},
    )
    db.session.commit()
    return jsonify(_recip_repr(r)), 201


@bp.get("")
@require_role("admin", "auditor")
def list_recipients():
    rows = db.session.execute(
        db.select(Recipient).order_by(Recipient.created_at.desc())
    ).scalars().all()
    return jsonify([_recip_repr(r) for r in rows]), 200


@bp.delete("/<uuid:recipient_id>")
@require_role("admin")
def delete_recipient(recipient_id: UUID):
    r = db.session.get(Recipient, recipient_id)
    if not r:
        return error_response(
            "RECIPIENT_NOT_FOUND", f"recipient {recipient_id} not found", 404
        )

    n_dists = db.session.execute(
        db.select(db.func.count()).select_from(Distribution)
        .where(Distribution.recipient_id == recipient_id)
    ).scalar_one()
    if n_dists > 0:
        return error_response(
            "RECIPIENT_IN_USE",
            f"cannot delete: {n_dists} distributions reference this recipient",
            409,
            details={"distribution_count": n_dists},
        )

    actor = current_actor_id()
    email = r.email
    db.session.delete(r)
    ledger.write_audit(
        "DELETE_RECIPIENT",
        actor_id=actor,
        target_type="recipient",
        target_id=recipient_id,
        metadata={"email": email},
    )
    db.session.commit()
    return "", 204
