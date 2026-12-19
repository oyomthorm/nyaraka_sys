"""End-to-end smoke test: aegis_freq watermark (in-process)."""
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


def _make_large_pdf(path):
    """~2200 glyphs on page 1 - enough for aegis_freq 1824 code bits."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    base = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    for i in range(20):
        line = (base * 4)[:110]
        page.insert_text((30, 50 + i * 20), line, fontsize=8)
    doc.save(path)
    doc.close()


def _make_small_pdf(path):
    """Few glyphs - aegis_freq should raise ValueError."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "SMALL DOC - too few glyphs for aegis", fontsize=14)
    doc.save(path)
    doc.close()


def _reset(app):
    with app.app_context():
        db.session.execute(db.delete(AuditLog))
        db.session.execute(db.delete(Evidence))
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


def _login(client):
    r = client.post("/auth/login", json={
        "email": "admin@nyaraka.local",
        "password": "TestPassword123!",
    })
    assert r.status_code == 200, r.data
    return r.get_json()["access_token"]


def main():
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
    _make_large_pdf(src_pdf)
    with open(src_pdf, "rb") as f:
        pdf_bytes = f.read()
    r = client.post("/documents", headers=auth,
        data={"file": (BytesIO(pdf_bytes), "aegis_e2e.pdf")},
        content_type="multipart/form-data")
    assert r.status_code == 201, r.data
    doc_id = r.get_json()["id"]
    print(f"1. upload: ok (doc={doc_id[:8]}...)")

    r = client.post("/recipients", headers=auth,
        json={"name": "Alice", "email": "alice@example.com"})
    assert r.status_code == 201
    recipient_id = r.get_json()["id"]
    print(f"2. recipient: ok ({recipient_id[:8]}...)")

    r = client.post(f"/documents/{doc_id}/distribute", headers=auth,
        json={"recipient_ids": [recipient_id], "method": "aegis_freq"})
    assert r.status_code == 202, r.data
    dist_id = r.get_json()["distribution_ids"][0]
    print("3. distribute (aegis_freq): ok (status=pending)")

    from nyaraka_worker.tasks.mark import mark_distribution
    res = mark_distribution.apply(args=[dist_id]).get()
    assert res["status"] == "done", f"mark failed: {res}"
    print(f"4. mark: ok (uri={res['watermarked_uri'][:16]}...)")

    r = client.get(f"/documents/{doc_id}/distributions", headers=auth)
    rows = r.get_json()
    assert len(rows) == 1 and rows[0]["status"] == "done"
    print("5. status=done via API: ok")

    r = client.get(f"/download/{dist_id}", headers=auth)
    assert r.status_code == 200, r.data
    leaked_bytes = r.data
    print(f"6. download: ok ({len(leaked_bytes)} bytes)")

    doc = pymupdf.open(stream=leaked_bytes, filetype="pdf")
    raw = doc[0].get_text("rawdict")
    n_glyphs = sum(len(span["chars"])
                   for block in raw["blocks"]
                   for line in block.get("lines", [])
                   for span in line.get("spans", []))
    doc.close()
    assert n_glyphs >= 1824, f"glyph count {n_glyphs} < 1824"
    print(f"7. glyph count preserved: ok ({n_glyphs} glyphs)")

    r = client.post("/forensics/decode", headers=auth,
        data={"file": (BytesIO(leaked_bytes), "leaked.pdf")},
        content_type="multipart/form-data")
    assert r.status_code == 202, r.data
    eid = r.get_json()["evidence_id"]
    print(f"8. evidence submitted: ok (evidence={eid[:8]}...)")

    from nyaraka_worker.tasks.decode import decode_evidence
    dec = decode_evidence.apply(args=[eid]).get()
    assert dec["confidence"] == "high", f"decode failed: {dec}"
    assert dec["matched_distribution_id"] == dist_id
    assert dec["matched_recipient_email"] == "alice@example.com"
    print("9. decode: ok (confidence=high, recipient=alice@example.com)")

    r = client.get(f"/forensics/evidence/{eid}", headers=auth)
    body = r.get_json()
    assert body["confidence"] == "high"
    assert body["report"]["method"] == "aegis_freq"
    assert body["report"]["doc_hash_prefix_matches"] is True
    print("10. evidence report: ok (method=aegis_freq)")

    # Small PDF -> mark fails gracefully
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf2:
        small_pdf = tf2.name
    _make_small_pdf(small_pdf)
    with open(small_pdf, "rb") as f:
        small_bytes = f.read()
    r = client.post("/documents", headers=auth,
        data={"file": (BytesIO(small_bytes), "small.pdf")},
        content_type="multipart/form-data")
    assert r.status_code == 201
    small_doc_id = r.get_json()["id"]

    r = client.post("/recipients", headers=auth,
        json={"name": "Bob", "email": "bob@example.com"})
    assert r.status_code == 201
    bob_id = r.get_json()["id"]

    r = client.post(f"/documents/{small_doc_id}/distribute", headers=auth,
        json={"recipient_ids": [bob_id], "method": "aegis_freq"})
    assert r.status_code == 202, r.data
    small_dist_id = r.get_json()["distribution_ids"][0]

    res2 = mark_distribution.apply(args=[small_dist_id]).get()
    assert res2["status"] == "failed", f"expected failed, got {res2}"
    assert "1824" in res2.get("error", "") or "glyph" in res2.get("error", "").lower()
    print(f"11. small PDF -> mark fails gracefully: ok")

    with app.app_context():
        bad = ledger.verify_chain()
        assert bad is None, f"chain broken at {bad}"
    print("12. audit chain intact: ok")

    Path(src_pdf).unlink(missing_ok=True)
    Path(small_pdf).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
