from uuid import UUID

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    get_jwt_identity,
    jwt_required,
)

from nyaraka.extensions import db, limiter
from nyaraka.models.user import User
from nyaraka.services import ledger, passwords
from nyaraka.services.errors import error_response

bp = Blueprint("auth", __name__, url_prefix="/auth")


def _token_pair(user: User) -> dict:
    identity = str(user.id)
    claims = {"role": user.role}
    access = create_access_token(identity=identity, additional_claims=claims)
    refresh = create_refresh_token(identity=identity, additional_claims=claims)
    expires = current_app.config["JWT_ACCESS_TOKEN_EXPIRES"]
    return {
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": int(expires.total_seconds()),
    }


@bp.post("/login")
@limiter.limit("10 per minute")
def login():
    body = request.get_json(silent=True) or {}
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    if not email or not password:
        return error_response("INVALID_INPUT", "email and password are required", 400)

    user = db.session.execute(
        db.select(User).where(User.email == email)
    ).scalar_one_or_none()

    if not user or not passwords.verify_password(user.password_hash, password):
        return error_response("INVALID_CREDENTIALS", "invalid email or password", 401)

    ledger.write_audit(
        "LOGIN",
        actor_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    db.session.commit()

    return jsonify(_token_pair(user)), 200


@bp.post("/refresh")
@jwt_required(refresh=True)
@limiter.limit("60 per hour")
def refresh():
    user_id = UUID(get_jwt_identity())
    user = db.session.get(User, user_id)
    if not user:
        return error_response("USER_NOT_FOUND", "user no longer exists", 404)
    return jsonify(_token_pair(user)), 200
