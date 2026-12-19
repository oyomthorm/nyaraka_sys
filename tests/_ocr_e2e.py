"""Prod e2e: pymupdf_text_ocr + print-scan simulation."""
import io, time, uuid, requests, pymupdf
BASE = "https://localhost"
requests.packages.urllib3.disable_warnings()

r = requests.post(f"{BASE}/auth/login", json={"email":"admin@nyaraka.local","password":"ChangeMe123!"}, verify=False)
r.raise_for_status(); H = {"Authorization": f"Bearer {r.json()['access_token']}"}
print(f"login: ok (token {len(H['Authorization'])-7} chars)")

# Source PDF
doc = pymupdf.open(); page = doc.new_page(width=595, height=842)
page.insert_text(point=(72,100), text="OCR E2E TEST - visible hex mark", fontsize=14)
pdf = doc.tobytes(); doc.close()

r = requests.post(f"{BASE}/documents", headers=H, files={"file":("ocr.pdf", pdf, "application/pdf")}, verify=False)
r.raise_for_status(); doc_id = r.json()["id"]
print(f"upload: ok ({doc_id})")

email = f"ocr+{uuid.uuid4().hex[:8]}@example.com"
r = requests.post(f"{BASE}/recipients", headers=H, json={"name":"OcrTest","email":email}, verify=False)
r.raise_for_status(); rid = r.json()["id"]
print(f"recipient: ok ({email})")

r = requests.post(f"{BASE}/documents/{doc_id}/distribute", headers=H,
                  json={"recipient_ids":[rid],"method":"pymupdf_text_ocr"}, verify=False)
r.raise_for_status(); did = r.json()["distribution_ids"][0]
print(f"distribute (pymupdf_text_ocr): ok ({did})")

for i in range(30):
    rows = requests.get(f"{BASE}/documents/{doc_id}/distributions", headers=H, verify=False).json()
    if rows and rows[0]["status"] == "done": print(f"mark: ok (poll {i})"); break
    time.sleep(2)
else: raise SystemExit("poll timed out")

marked = requests.get(f"{BASE}/download/{did}", headers=H, verify=False).content
print(f"download: ok ({len(marked)} bytes)")

# Simulate print+scan of the marked PDF
src = pymupdf.open(stream=marked, filetype="pdf")
out = pymupdf.open()
for pg in src:
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(200/72, 200/72))
    np_ = out.new_page(width=pg.rect.width, height=pg.rect.height)
    np_.insert_image(pg.rect, pixmap=pix)
scanned_bytes = out.tobytes()
src.close(); out.close()
print(f"simulate scan: ok ({len(scanned_bytes)} bytes)")

# Confirm scan has no text layer (this is what print+scan does)
sdoc = pymupdf.open(stream=scanned_bytes, filetype="pdf")
print(f"scan page 1 text length: {len(sdoc[0].get_text('text'))} (expect 0)")
sdoc.close()

# Submit scan for forensics
r = requests.post(f"{BASE}/forensics/decode", headers=H,
                  files={"file":("scanned.pdf", scanned_bytes, "application/pdf")}, verify=False)
r.raise_for_status(); eid = r.json()["evidence_id"]
print(f"evidence submitted: ok ({eid})")

for i in range(30):
    ev = requests.get(f"{BASE}/forensics/evidence/{eid}", headers=H, verify=False).json()
    if ev.get("status") == "done": break
    time.sleep(2)

print(f"forensics: confidence={ev['confidence']}")
rcpt = (ev.get("matched_recipient") or {}).get("email")
print(f"matched: {rcpt}")

if ev["confidence"] == "high" and rcpt == email:
    print("\n🎉 OCR E2E PASS — scanned leak recovered via OCR")
else:
    print(f"\n❌ OCR E2E FAIL — confidence={ev['confidence']}, matched={rcpt}")
    raise SystemExit(1)
