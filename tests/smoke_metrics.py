"""Smoke test: /metrics Prometheus endpoint."""
import os
from uuid import uuid4

os.environ.setdefault("NYARAKA_MASTER_KEY", "11" * 32)

from nyaraka.app import create_app
from nyaraka.extensions import db
from nyaraka.models.document import Document
from nyaraka.models.recipient import Recipient
from nyaraka.models.user import User
from nyaraka.services import passwords


def _reset(app):
    from nyaraka.models.audit import AuditLog
    from nyaraka.models.distribution import Distribution
    from nyaraka.models.evidence import Evidence
    with app.app_context():
        db.session.execute(db.delete(AuditLog))
        db.session.execute(db.delete(Evidence))
        db.session.execute(db.delete(Distribution))
        db.session.execute(db.delete(Document))
        db.session.execute(db.delete(Recipient))
        db.session.execute(db.delete(User))
        db.session.commit()


def _seed_user(app, email, role):
    with app.app_context():
        u = User(
            email=email,
            password_hash=passwords.hash_password("TestPassword123!"),
            role=role,
        )
        db.session.add(u)
        db.session.commit()


def _login(client, email):
    r = client.post("/auth/login", json={"email": email, "password": "TestPassword123!"})
    assert r.status_code == 200, r.data
    return r.get_json()["access_token"]


def main() -> None:
    app = create_app()
    _reset(app)
    _seed_user(app, "admin@nyaraka.local", "admin")
    _seed_user(app, "auditor@nyaraka.local", "auditor")

    client = app.test_client()
    admin_tok = _login(client, "admin@nyaraka.local")
    auditor_tok = _login(client, "auditor@nyaraka.local")
    H_admin = {"Authorization": f"Bearer {admin_tok}"}
    H_auditor = {"Authorization": f"Bearer {auditor_tok}"}

    # 1. anonymous -> 401
    r = client.get("/metrics")
    assert r.status_code == 401, r.status_code
    print("anonymous 401: ok")

    # 2. auditor -> 403
    r = client.get("/metrics", headers=H_auditor)
    assert r.status_code == 403, r.status_code
    print("auditor 403: ok")

    # 3. admin -> 200, text/plain
    r = client.get("/metrics", headers=H_admin)
    assert r.status_code == 200, r.data
    ct = r.headers.get("Content-Type", "")
    assert "text/plain" in ct, ct
    print(f"admin 200: ok (content-type: {ct})")

    # 4. metric names present
    body = r.data.decode("utf-8")
    for name in (
        "nyaraka_documents_total",
        "nyaraka_recipients_total",
        "nyaraka_distributions_total",
        "nyaraka_evidence_total",
        "nyaraka_audit_chain_ok",
    ):
        assert name in body, f"missing: {name}"
    print("metric names (5): ok")

    # 5. chain gauge = 1
    assert "nyaraka_audit_chain_ok 1.0" in body, body[:400]
    print("audit_chain_ok=1: ok")

    # 6. after a document, gauge reflects it
    with app.app_context():
        d = Document(
            id=uuid4(),
            filename="m.pdf",
            storage_uri="masters/x.pdf",
            original_hash="aa" * 32,
        )
        db.session.add(d)
        db.session.commit()

    r = client.get("/metrics", headers=H_admin)
    body = r.data.decode("utf-8")
    assert "nyaraka_documents_total 1.0" in body, body[:400]
    print("documents_total=1: ok")


if __name__ == "__main__":
    main()
