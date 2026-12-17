from flask import Blueprint, jsonify, request

from nyaraka.extensions import db, limiter
from nyaraka.middleware.rbac import current_actor_id, require_role
from nyaraka.models.document import Document
from nyaraka.services import ledger, storage
from nyaraka.services.errors import error_response

bp = Blueprint("documents", __name__, url_prefix="/documents")


def _doc_repr(doc: Document) -> dict:
    return {
        "id": str(doc.id),
        "filename": doc.filename,
        "original_hash": doc.original_hash,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
    }


@bp.post("")
@require_role("admin")
@limiter.limit("20 per minute")
def upload():
    if "file" not in request.files:
        return error_response("NO_FILE", "multipart field 'file' is required", 400)
    f = request.files["file"]
    if not f.filename:
        return error_response("EMPTY_FILENAME", "uploaded file has no filename", 400)
    data = f.read()
    if not data:
        return error_response("EMPTY_FILE", "uploaded file is empty", 400)

    uri, sha = storage.put("masters", data)
    actor_id = current_actor_id()

    doc = Document(
        filename=f.filename,
        storage_uri=uri,
        original_hash=sha,
        uploaded_by=actor_id,
    )
    db.session.add(doc)
    db.session.flush()

    ledger.write_audit(
        "UPLOAD",
        actor_id=actor_id,
        target_type="document",
        target_id=doc.id,
        metadata={"filename": f.filename, "sha256": sha, "size": len(data)},
    )
    db.session.commit()
    return jsonify(_doc_repr(doc)), 201


@bp.get("")
@require_role("admin", "auditor")
def list_documents():
    rows = db.session.execute(
        db.select(Document).order_by(Document.created_at.desc())
    ).scalars().all()
    return jsonify([_doc_repr(d) for d in rows]), 200


@bp.get("/<uuid:doc_id>")
@require_role("admin", "auditor")
def get_document(doc_id):
    doc = db.session.get(Document, doc_id)
    if not doc:
        return error_response("DOCUMENT_NOT_FOUND", f"document {doc_id} not found", 404)
    body = _doc_repr(doc)
    body["distributions"] = []
    return jsonify(body), 200
