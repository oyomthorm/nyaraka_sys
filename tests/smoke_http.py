"""Smoke test: full HTTP layer through Flask test client.

WARNING: wipes users, documents, and audit_log. Dev database only.
"""
from io import BytesIO

from nyaraka.app import create_app
from nyaraka.extensions import db
from nyaraka.models.audit import AuditLog
from nyaraka.models.document import Document
from nyaraka.models.user import User
from nyaraka.services import ledger, passwords


def _reset(app) -> None:
    with app.app_context():
        db.session.execute(db.delete(AuditLog))
        db.session.execute(db.delete(Document))
        db.session.execute(db.delete(User))
        db.session.commit()


def _seed_admin(app, email: str, password: str) -> str:
    with app.app_context():
        user = User(
            email=email,
            password_hash=passwords.hash_password(password),
            role="admin",
        )
        db.session.add(user)
        db.session.flush()
        ledger.write_audit(
            "SEED_ADMIN",
            target_type="user",
            target_id=user.id,
            metadata={"email": email},
        )
        db.session.commit()
        return str(user.id)


def main() -> None:
    app = create_app()
    _reset(app)

    admin_id = _seed_admin(app, "admin@nyaraka.local", "TestPassword123!")
    print(f"seeded admin: {admin_id}")

    client = app.test_client()

    # ---- health
    r = client.get("/healthz")
    assert r.status_code == 200 and r.get_json() == {"status": "ok"}
    print("healthz: ok")

    r = client.get("/readyz")
    assert r.status_code == 200
    print("readyz: ok")

    # ---- login
    r = client.post("/auth/login", json={"email": "admin@nyaraka.local", "password": "TestPassword123!"})
    assert r.status_code == 200, r.data
    body = r.get_json()
    assert "access_token" in body and "refresh_token" in body
    token = body["access_token"]
    print("login: ok")

    # ---- bad password rejected
    r = client.post("/auth/login", json={"email": "admin@nyaraka.local", "password": "wrong"})
    assert r.status_code == 401, r.data
    print("bad login rejected: ok")

    # ---- upload (happy path)
    payload = b"%PDF-1.4 fake nyaraka smoke test\\n"
    r = client.post(
        "/documents",
        headers={"Authorization": f"Bearer {token}"},
        data={"file": (BytesIO(payload), "smoke.pdf")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 201, r.data
    doc = r.get_json()
    assert doc["filename"] == "smoke.pdf"
    assert len(doc["original_hash"]) == 64
    print(f"upload: ok (id={doc['id'][:8]}..., sha={doc['original_hash'][:12]}...)")

    # ---- upload without auth
    r = client.post(
        "/documents",
        data={"file": (BytesIO(payload), "smoke2.pdf")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 401, r.data
    print("upload requires auth: ok")

    # ---- list
    r = client.get("/documents", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.data
    assert len(r.get_json()) == 1
    print("list documents: ok")

    # ---- detail
    r = client.get(f"/documents/{doc['id']}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.data
    assert r.get_json()["id"] == doc["id"]
    print("get document: ok")

    # ---- 404
    r = client.get("/documents/00000000-0000-0000-0000-000000000000", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404, r.data
    print("missing document 404: ok")

    # ---- chain integrity
    with app.app_context():
        bad = ledger.verify_chain()
        assert bad is None, f"chain broken at {bad}"
    print("audit chain intact: ok")


if __name__ == "__main__":
    main()
