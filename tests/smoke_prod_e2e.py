"""Prod-stack e2e smoke test through HTTPS gateway (self-signed cert)."""
import sys
import time

import pymupdf
import requests

BASE = "https://localhost"
TIMEOUT = 30
SSL = False  # self-signed cert on localhost


def main() -> None:
    # 1. Login
    r = requests.post(
        f"{BASE}/auth/login",
        json={"email": "admin@nyaraka.local", "password": "ChangeMe123!"},
        verify=SSL, timeout=TIMEOUT,
    )
    r.raise_for_status()
    tok = r.json()["access_token"]
    print(f"token: {len(tok)} chars")
    H = {"Authorization": f"Bearer {tok}"}

    # 2. Create PDF
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text(point=(72, 100), text="CONFIDENTIAL - prod e2e test", fontsize=14)
    pdf_bytes = doc.tobytes()
    doc.close()
    print(f"pdf: {len(pdf_bytes)} bytes")

    # 3. Upload
    r = requests.post(
        f"{BASE}/documents",
        headers=H,
        files={"file": ("e2e.pdf", pdf_bytes, "application/pdf")},
        verify=SSL, timeout=TIMEOUT,
    )
    r.raise_for_status()
    doc_id = r.json()["id"]
    print(f"doc_id: {doc_id}")

    # 4. Recipient (unique email each run so re-runs are idempotent)
    import uuid as _uuid
    rcpt_email = f"prodtest+{_uuid.uuid4().hex[:8]}@example.com"
    r = requests.post(
        f"{BASE}/recipients",
        headers=H,
        json={"name": "ProdTest", "email": rcpt_email},
        verify=SSL, timeout=TIMEOUT,
    )
    r.raise_for_status()
    rid = r.json()["id"]
    print(f"recipient_id: {rid} ({rcpt_email})")

    # 5. Distribute with dct_page_image
    r = requests.post(
        f"{BASE}/documents/{doc_id}/distribute",
        headers=H,
        json={"recipient_ids": [rid], "method": "dct_page_image"},
        verify=SSL, timeout=TIMEOUT,
    )
    r.raise_for_status()
    print(f"distribute: {r.json()}")

    # 6. Poll until done
    for i in range(30):
        r = requests.get(
            f"{BASE}/documents/{doc_id}/distributions",
            headers=H, verify=SSL, timeout=TIMEOUT,
        )
        r.raise_for_status()
        rows = r.json()
        if rows and rows[0]["status"] == "done":
            print(f"poll {i}: done")
            break
        time.sleep(2)
    else:
        print(f"distributions after polling: {rows}")
        sys.exit(1)

    did = rows[0]["id"]
    print(f"dist_id: {did}")

    # 7. Download marked copy
    r = requests.get(
        f"{BASE}/download/{did}",
        headers=H, verify=SSL, timeout=TIMEOUT,
    )
    r.raise_for_status()
    marked_bytes = r.content
    print(f"marked: {len(marked_bytes)} bytes")

    # 8. T2 check â€” page 1 must have no text
    doc = pymupdf.open(stream=marked_bytes, filetype="pdf")
    text = doc[0].get_text("text")
    doc.close()
    print(f"page 1 text length: {len(text)}")
    if text.strip() == "":
        print("T2 CLOSED: page 1 has no text")
    else:
        print(f"T2 FAIL: {text[:100]!r}")
        sys.exit(1)

    # 9. Submit for forensics + poll
    r = requests.post(
        f"{BASE}/forensics/decode",
        headers=H,
        files={"file": ("leaked.pdf", marked_bytes, "application/pdf")},
        verify=SSL, timeout=TIMEOUT,
    )
    r.raise_for_status()
    eid = r.json()["evidence_id"]
    print(f"evidence_id: {eid}")

    for i in range(20):
        r = requests.get(
            f"{BASE}/forensics/evidence/{eid}",
            headers=H, verify=SSL, timeout=TIMEOUT,
        )
        r.raise_for_status()
        ev = r.json()
        if ev.get("status") == "done":
            break
        time.sleep(2)

    print(f"evidence: confidence={ev.get("confidence")}")
    recipient = (ev.get("matched_recipient") or {}).get("email")
    print(f"matched_recipient: {recipient}")
    if ev.get("confidence") != "high":
        sys.exit(1)
    print("PROD E2E PASS")


if __name__ == "__main__":
    main()
