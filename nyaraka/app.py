from flask import Flask


def create_app(config_object: str | None = None) -> Flask:
    app = Flask(__name__)

    if config_object:
        app.config.from_object(config_object)
    else:
        from nyaraka.config import Config
        app.config.from_object(Config)

    from nyaraka.extensions import db, jwt
    db.init_app(app)
    jwt.init_app(app)

    from nyaraka import models  # noqa: F401

    from nyaraka.blueprints.auth import bp as auth_bp
    from nyaraka.blueprints.distribution import bp as distribution_bp
    from nyaraka.blueprints.documents import bp as documents_bp
    from nyaraka.blueprints.forensics import forensics_bp
    from nyaraka.blueprints.recipients import bp as recipients_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(documents_bp)
    app.register_blueprint(recipients_bp)
    app.register_blueprint(distribution_bp)
    app.register_blueprint(forensics_bp)

    from nyaraka.cli import nyaraka_cli
    app.cli.add_command(nyaraka_cli)

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/")
    def index():
        return {
            "service": "nyaraka",
            "version": "0.1.0",
            "docs": "docs/api-reference.md",
            "endpoints": {
                "health":      ["GET  /healthz", "GET  /readyz"],
                "auth":        ["POST /auth/login", "POST /auth/refresh"],
                "documents":   ["GET  /documents", "POST /documents", "GET /documents/<id>"],
                "recipients":  ["GET  /recipients", "POST /recipients", "DELETE /recipients/<id>"],
                "distribution":[
                    "POST /documents/<id>/distribute",
                    "GET  /documents/<id>/distributions",
                    "GET  /download/<distribution_id>",
                ],
                "forensics":   [
                    "POST /forensics/decode",
                    "GET  /forensics/evidence/<id>",
                ],
            },
        }
    @app.get("/readyz")
    def readyz():
        try:
            db.session.execute(db.text("SELECT 1"))
        except Exception:
            return {"status": "error", "detail": "db_unreachable"}, 503
        return {"status": "ok"}

    return app

