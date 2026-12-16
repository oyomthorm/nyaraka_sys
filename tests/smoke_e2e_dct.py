"""End-to-end smoke test: dct_page_image covert watermark."""
import os
import tempfile
from io import BytesIO
from pathlib import Path

import pymupdf

from nyaraka.app import create_app
from nyaraka.extensions import db
from nyaraka.models.audit import AuditLog
from nyaraka.models.distribution import Distribution
from nyaraka.models.document import Document
from nyaraka.models.evidence import Evidence
from nyaraka.models.recipient import Recipient
from nyaraka.models.user import User
from nyaraka.services import ledger, passwords


def _make_pdf(path: str, text: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text(point=(72, 100), text=text, fontsize=14)
    doc.save(path)
    doc.close()


def _extract_text_from_bytes(pdf_bytes: bytes) -> str:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        return doc[0].get_text("text")
    finally:
        doc.close()


def _reset(app) -> None:
    with app.app_context():
        db.session.execute(db.delete(AuditLog))
        db.session.execute(db.delete(Evidence))
        db.session.execute(db.delete(Distribution))
        db.session.execute(db.delete(Document))
        db.session.execute(db.delete(Recipient))
        db.session.execute(db.delete(User))
        db.session.commit()


def _seed_admin(app) -> None:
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


def main() -> None:
    os.environ["NYARAKA_ASYNC_JOBS"] = "0"

    app = create_app()
    _reset(app)
    _seed_admin(app)
    client = app.test_client()
    token = _login(client)
    auth = {"Authorization": f"Bearer {token}"}
    print("login: ok")

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
        src_pdf = tf.name
    _make_pdf(src_pdf, "CONFIDENTIAL - Nyaraka dct e2e test document.")
    with open(src_pdf, "rb") as f:
        pdf_bytes = f.read()
    r = client.post(
        "/documents",
        headers=auth,
        data={"file": (BytesIO(pdf_bytes), "dct_e2e.pdf")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 201, r.data
    doc_id = r.get_json()["id"]
    print(f"1. upload: ok (doc={doc_id[:8]}...)")

    r = client.post(
        "/recipients",
        headers=auth,
        json={"name": "Bob", "email": "bob@example.com"},
    )
    assert r.status_code == 201
    recipient_id = r.get_json()["id"]
    print(f"2. recipient: ok ({recipient_id[:8]}...)")

    r = client.post(
        f"/documents/{doc_id}/distribute",
        headers=auth,
        json={
            "recipient_ids": [recipient_id],
            "method": "dct_page_image",
        },
    )
    assert r.status_code == 202, r.data
    dist_id = r.get_json()["distribution_ids"][0]
    print("3. distribute (dct_page_image): ok (status=pending)")

    from nyaraka_worker.tasks.mark import mark_distribution
    res = mark_distribution.apply(args=[dist_id]).get()
    assert res["status"] == "done", res
    uri = res["watermarked_uri"]
    print(f"4. mark: ok (uri={uri[:16]}...)")

    r = client.get(f"/documents/{doc_id}/distributions", headers=auth)
    assert r.status_code == 200
    rows = r.get_json()
    assert len(rows) == 1
    assert rows[0]["status"] == "done"
    print("5. status=done via API: ok")

    r = client.get(f"/download/{dist_id}", headers=auth)
    assert r.status_code == 200, r.data
    leaked_bytes = r.data
    assert len(leaked_bytes) > 0
    print(f"6. download: ok ({len(leaked_bytes)} bytes)")

    # T2 ASSERTION: page 1 text extraction must be empty (image-only)
    visible = _extract_text_from_bytes(leaked_bytes)
    assert visible.strip() == "", f"page 1 has text: {visible[:200]!r}"
    print("7. T2: page 1 text extraction is empty: ok")

    r = client.post(
        "/forensics/decode",
        headers=auth,
        data={"file": (BytesIO(leaked_bytes), "leaked_dct.pdf")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 202, r.data
    body = r.get_json()
    evidence_id = body["evidence_id"]
    print(f"8. evidence submitted: ok (evidence={evidence_id[:8]}...)")

    from nyaraka_worker.tasks.decode import decode_evidence
    dec = decode_evidence.apply(args=[evidence_id]).get()
    assert dec["confidence"] == "high", dec
    assert dec["matched_distribution_id"] == dist_id
    assert dec["matched_recipient_email"] == "bob@example.com"
    email = dec["matched_recipient_email"]
    print(f"9. decode: ok (confidence=high, recipient={email})")

    r = client.get(f"/forensics/evidence/{evidence_id}", headers=auth)
    assert r.status_code == 200
    body = r.get_json()
    assert body["confidence"] == "high"
    assert body["report"]["method"] == "dct_page_image"
    assert body["report"]["doc_hash_prefix_matches"] is True
    print("10. evidence report: ok (method=dct_page_image)")

    # clean PDF -> none
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf2:
        clean_pdf = tf2.name
    _make_pdf(clean_pdf, "CLEAN - not distributed")
    with open(clean_pdf, "rb") as f:
        clean_bytes = f.read()

    r = client.post(
        "/forensics/decode",
        headers=auth,
        data={"file": (BytesIO(clean_bytes), "clean.pdf")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 202
    clean_evidence_id = r.get_json()["evidence_id"]

    dec2 = decode_evidence.apply(args=[clean_evidence_id]).get()
    assert dec2["confidence"] == "none", dec2
    print("11. clean PDF -> confidence=none: ok")

    with app.app_context():
        bad = ledger.verify_chain()
        assert bad is None, f"chain broken at {bad}"
    print("12. audit chain intact: ok")

    Path(src_pdf).unlink(missing_ok=True)
    Path(clean_pdf).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
