"""Smoke test: recipients + distribution wiring (Batch 4).

Wipes users, documents, recipients, distributions, audit_log.
Dev DB only.
"""
from io import BytesIO

from nyaraka.app import create_app
from nyaraka.extensions import db
from nyaraka.models.audit import AuditLog
from nyaraka.models.distribution import Distribution
from nyaraka.models.document import Document
from nyaraka.models.recipient import Recipient
from nyaraka.models.user import User
from nyaraka.services import fingerprint, ledger, passwords


def _reset(app):
    with app.app_context():
        db.session.execute(db.delete(AuditLog))
        db.session.execute(db.delete(Distribution))
        db.session.execute(db.delete(Document))
        db.session.execute(db.delete(Recipient))
        db.session.execute(db.delete(User))
        db.session.commit()


def _seed_admin(app):
    with app.app_context():
        u = User(
            email="admin@nyaraka.local",
            password_hash=passwords.hash_password("TestPassword123!"),
            role="admin",
        )
        db.session.add(u)
        db.session.commit()


def _login(client) -> str:
    r = client.post("/auth/login", json={
        "email": "admin@nyaraka.local",
        "password": "TestPassword123!",
    })
    assert r.status_code == 200, r.data
    return r.get_json()["access_token"]


def _upload(client, token) -> str:
    payload = b"%PDF-1.4 batch4 smoke test\\n"
    r = client.post(
        "/documents",
        headers={"Authorization": f"Bearer {token}"},
        data={"file": (BytesIO(payload), "b4.pdf")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 201, r.data
    return r.get_json()["id"]


def _add_recipient(client, token, name, email) -> str:
    r = client.post(
        "/recipients",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": name, "email": email},
    )
    assert r.status_code == 201, r.data
    return r.get_json()["id"]


def main():
    app = create_app()
    _reset(app)
    _seed_admin(app)
    client = app.test_client()
    token = _login(client)
    auth = {"Authorization": f"Bearer {token}"}
    print("login: ok")

    doc_id = _upload(client, token)
    print(f"upload: ok (doc={doc_id[:8]}...)")

    r1 = _add_recipient(client, token, "Alice", "alice@example.com")
    r2 = _add_recipient(client, token, "Bob", "bob@example.com")
    print(f"recipients: ok ({r1[:8]}, {r2[:8]})")

    r = client.post("/recipients", headers=auth, json={"name": "Alice2", "email": "alice@example.com"})
    assert r.status_code == 409
    print("duplicate recipient rejected: ok")

    r = client.get("/recipients", headers=auth)
    assert r.status_code == 200 and len(r.get_json()) == 2
    print("list recipients: ok")

    r = client.post(
        f"/documents/{doc_id}/distribute",
        headers=auth,
        json={"recipient_ids": [r1, r2]},
    )
    assert r.status_code == 202, r.data
    body = r.get_json()
    assert body["queued"] == 2
    dist_ids = body["distribution_ids"]
    print(f"distribute (pymupdf_text): ok -> {len(dist_ids)} rows")

    r = client.post(
        f"/documents/{doc_id}/distribute",
        headers=auth,
        json={"recipient_ids": [r1]},
    )
    assert r.status_code == 409
    assert r.get_json()["error"]["code"] == "ALREADY_DISTRIBUTED"
    print("duplicate distribute rejected: ok")

    # covertness enforcement
    doc_id2 = _upload(client, token)
    r = client.post(
        f"/documents/{doc_id2}/distribute",
        headers=auth,
        json={
            "recipient_ids": [r1],
            "method": "pymupdf_text",
            "require_covert": True,
        },
    )
    assert r.status_code == 400, r.data
    assert r.get_json()["error"]["code"] == "COVERTNESS_REQUIRED"
    print("covertness enforcement: ok")

    r = client.post(
        f"/documents/{doc_id2}/distribute",
        headers=auth,
        json={"recipient_ids": [r1], "method": "bogus"},
    )
    assert r.status_code == 400
    assert r.get_json()["error"]["code"] == "UNKNOWN_METHOD"
    print("unknown method rejected: ok")

    r = client.get(f"/documents/{doc_id}/distributions", headers=auth)
    assert r.status_code == 200
    rows = r.get_json()
    assert len(rows) == 2
    for row in rows:
        assert row["status"] == "pending"
        assert row["marking_method"] == "pymupdf_text"
        assert row["recipient"]["email"] in ("alice@example.com", "bob@example.com")
    print("list distributions (pending, aegis): ok")

    # payloads must be parseable and unique per row
    with app.app_context():
        rows = db.session.execute(db.select(Distribution)).scalars().all()
        assert len(rows) == 2
        seen_payloads = set()
        for d in rows:
            fp = d.fingerprint_payload
            assert fp not in seen_payloads, "duplicate payload across pending rows"
            seen_payloads.add(fp)
            if fp.startswith("pending:"):
                # Web-side placeholder. Worker builds the real payload on mark
                # (security.md section 3: web must never hold NYARAKA_MASTER_KEY).
                assert fp == f"pending:{d.recipient_id}:{d.document_id}", fp[:40]
            else:
                # Post-mark: real AEAD payload
                raw = bytes.fromhex(fp)
                parsed = fingerprint.parse(raw)
                assert parsed is not None
                assert str(parsed.recipient_id) == str(d.recipient_id)
                assert str(parsed.document_id) == str(d.document_id)
    print("payloads decrypt + unique: ok")

    # download must be 409 while pending
    r = client.get(f"/download/{dist_ids[0]}", headers=auth)
    assert r.status_code == 409, r.data
    assert r.get_json()["error"]["code"] == "NOT_READY"
    print("download pending -> 409: ok")

    # delete blocked when referenced
    r = client.delete(f"/recipients/{r1}", headers=auth)
    assert r.status_code == 409
    assert r.get_json()["error"]["code"] == "RECIPIENT_IN_USE"
    print("delete referenced recipient -> 409: ok")

    # delete unused recipient works
    r3 = _add_recipient(client, token, "Carol", "carol@example.com")
    r = client.delete(f"/recipients/{r3}", headers=auth)
    assert r.status_code == 204, r.data
    print("delete unused recipient -> 204: ok")

    # chain intact
    with app.app_context():
        bad = ledger.verify_chain()
        assert bad is None, f"chain broken at {bad}"
    print("audit chain intact: ok")


if __name__ == "__main__":
    main()

