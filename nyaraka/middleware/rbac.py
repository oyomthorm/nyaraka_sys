"""Role-based access control decorators backed by Flask-JWT-Extended."""
from functools import wraps
from typing import Callable
from uuid import UUID

from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request

from nyaraka.services.errors import error_response


def require_role(*allowed_roles: str) -> Callable:
    """Enforce a valid access token whose role claim is in allowed_roles.

    Usage:
        @bp.post("/x")
        @require_role("admin")
        def x(): ...
    """
    allowed = set(allowed_roles)

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            role = claims.get("role")
            if role not in allowed:
                return error_response(
                    "FORBIDDEN",
                    f"Role '{role}' cannot access this resource",
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def current_actor_id() -> UUID:
    """Return the UUID of the JWT subject (caller must be inside require_role)."""
    return UUID(get_jwt_identity())


def current_role() -> str:
    """Return the role claim of the current JWT."""
    return get_jwt().get("role", "")
