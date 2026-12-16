"""Lazily-built singleton Flask app for use inside Celery tasks.

Cached so we reuse one engine / connection pool across task invocations.
"""
from flask import Flask

_flask_app: Flask | None = None


def get_flask_app() -> Flask:
    global _flask_app
    if _flask_app is None:
        from nyaraka.app import create_app
        _flask_app = create_app()
    return _flask_app
