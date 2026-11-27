"""JSON error response helper - matches docs/api-reference.md format."""
from typing import Any

from flask import jsonify


def error_response(
    code: str,
    message: str,
    status: int = 400,
    details: dict[str, Any] | None = None,
):
    """Build a uniform JSON error and HTTP status tuple.

    Example body:
      { "error": { "code": "FORBIDDEN", "message": "...", "details": {} } }
    """
    body = {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        }
    }
    return jsonify(body), status
