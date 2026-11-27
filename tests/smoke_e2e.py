"""End-to-end forensic demonstration.

Upload -> distribute -> mark -> download -> leak -> decode -> attribution.
Runs mark/decode tasks synchronously via .apply() so no broker is needed.
"""
import io
import os
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nyaraka.app import create_app
from nyaraka.extensions import db
from nyaraka.models import AuditLog, Distribution, Recipient, User
from nyaraka.services import ledger


def _purge_broker():
    import shutil
    for sub in (".celery/broker", ".celery/results"):
        root = Path(sub)
        if not root.exists():
            continue
        for item in root.iterdir():
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink()
            except OSError:
                pass


def _make_pdf(text):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    buf = io.BytesIO()
    doc.save(buf, garbage=4, deflate=True)
    doc.close()
    return buf.getvalue()


def _ensure_admin(app, email="admin@nyaraka.test", password="adminpass123"):
    from nyaraka.services.passwords import hash_password
    with app.app_context():
        u = User.query.filter_by(email=email).first()
        if u is None:
            u = User(email=email, password_hash=hash_password(password), role="admin")
            db.session.add(u)
            db.session.commit()
        return u.id


def _login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()["access_token"]


def _extract_dist_ids(body):
    if isinstance(body, list):
        return [x if isinstance(x, (int, str)) else x.get("id") for x in body]
    for key in ("distribution_ids", "distributions", "ids", "distribution_id"):
        v = body.get(key)
        if v is None:
            continue
        if isinstance(v, list):
            return [x if isinstance(x, (int, str)) else x.get("id") for x in v]
        return [v]
    return []


def main():
    _purge_broker()
    app = create_app()
    app.config["TESTING"] = True
    _ensure_admin(app)
    client = app.test_client()
    token = _login(client, "admin@nyaraka.test", "adminpass123")
    auth = {"Authorization": "Bearer " + token}

    # 1. Upload a real PDF
    pdf_bytes = _make_pdf("Nyaraka confidential memo - distribution test")
    r = client.post(
        "/documents",
        data={"file": (io.BytesIO(pdf_bytes), "memo.pdf")},
        headers=auth,
        content_type="multipart/form-data",
    )
    assert r.status_code == 201, r.get_data(as_text=True)
    doc_id = r.get_json()["id"]
    print("[ok] uploaded document " + str(doc_id))

    # 2. Add a recipient
    r = client.post(
        "/recipients",
        json={"name": "Alice Example", "email": "alice+" + uuid4().hex[:6] + "@example.com"},
        headers=auth,
    )
    assert r.status_code == 201, r.get_data(as_text=True)
    recip = r.get_json()
    recip_id = recip["id"]
    recip_email = recip["email"]
    print("[ok] recipient " + recip_email)

    # 3. Distribute
    r = client.post(
        "/documents/" + str(doc_id) + "/distribute",
        json={"recipient_ids": [recip_id], "marking_method": "pymupdf_text"},
        headers=auth,
    )
    assert r.status_code == 202, r.get_data(as_text=True)
    dist_ids = _extract_dist_ids(r.get_json())
    assert dist_ids, r.get_json()
    dist_id = dist_ids[0]
    print("[ok] distribute queued: " + str(dist_ids))

    # 4. Run mark task synchronously
    from nyaraka_worker.tasks.mark import mark_distribution
    res = mark_distribution.apply(args=(dist_id,)).get()
    assert res.get("ok"), res
    print("[ok] mark task: " + str(res))

    # 5. Verify status and download
    r = client.get("/documents/" + str(doc_id) + "/distributions", headers=auth)
    assert r.status_code == 200, r.get_data(as_text=True)
    rows = r.get_json()
    target = next(x for x in rows if x["id"] == dist_id)
    assert target["status"] == "done", target
    print("[ok] distribution status=done")

    r = client.get("/download/" + str(dist_id), headers=auth)
    assert r.status_code == 200, r.get_data(as_text=True)
    watermarked = r.data
    assert watermarked and watermarked != pdf_bytes
    print("[ok] download " + str(len(watermarked)) + " bytes (orig " + str(len(pdf_bytes)) + ")")

    # 6. Leak to disk
    fh = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    fh.write(watermarked)
    fh.close()
    leaked_path = fh.name
    print("[ok] leaked copy at " + leaked_path)

    # 7. Submit leak
    with open(leaked_path, "rb") as rf:
        leaked_bytes = rf.read()
    r = client.post(
        "/forensics/decode",
        data={"file": (io.BytesIO(leaked_bytes), "leaked.pdf")},
        headers=auth,
        content_type="multipart/form-data",
    )
    assert r.status_code == 202, r.get_data(as_text=True)
    ev_id = r.get_json()["evidence_id"]
    print("[ok] evidence queued: " + str(ev_id))

    # 8. Run decode synchronously
    from nyaraka_worker.tasks.decode import decode_evidence
    res = decode_evidence.apply(args=(ev_id,)).get()
    assert res.get("ok"), res
    assert res["matched"] is True, res
    assert res["confidence"] == "high", res
    print("[ok] decode: " + str(res))

    # 9. Evidence endpoint
    r = client.get("/forensics/evidence/" + str(ev_id), headers=auth)
    assert r.status_code == 200, r.get_data(as_text=True)
    ev = r.get_json()
    assert ev["confidence"] == "high", ev
    assert ev["matched_distribution_id"] == dist_id, ev
    print("[ok] evidence matched: " + str(ev["matched_distribution_id"]))

    # 10. Correct recipient attribution
    with app.app_context():
        match = db.session.get(Distribution, ev["matched_distribution_id"])
        assert match is not None
        recip_row = db.session.get(Recipient, match.recipient_id)
        assert recip_row is not None
        assert recip_row.email == recip_email, (recip_row.email, recip_email)
    print("[ok] attributed to " + recip_email)

    # 11. Audit chain
    with app.app_context():
        actions = [a.action for a in AuditLog.query.all()]
        assert "DISTRIBUTED" in actions, actions
        assert "DECODE" in actions, actions
        ok = ledger.verify_chain()
        assert ok is None, f"audit chain broken at row {ok}"
    print("[ok] audit chain intact; DISTRIBUTED and DECODE present")

    # 12. Negative: decode a PDF never distributed
    other_pdf = _make_pdf("Nyaraka - not part of any distribution")
    r = client.post(
        "/forensics/decode",
        data={"file": (io.BytesIO(other_pdf), "clean.pdf")},
        headers=auth,
        content_type="multipart/form-data",
    )
    assert r.status_code == 202, r.get_data(as_text=True)
    ev2_id = r.get_json()["evidence_id"]
    res2 = decode_evidence.apply(args=(ev2_id,)).get()
    assert res2.get("ok"), res2
    assert res2["matched"] is False, res2
    assert res2["confidence"] == "none", res2
    print("[ok] negative case: " + str(res2))

    try:
        os.unlink(leaked_path)
    except OSError:
        pass

    print("")
    print("E2E smoke test: PASS")


if __name__ == "__main__":
    main()

