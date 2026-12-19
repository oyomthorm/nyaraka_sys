"""Prod e2e: aegis_freq through nginx TLS + Redis + workers."""
import time, uuid, requests, pymupdf
BASE = "https://localhost"
requests.packages.urllib3.disable_warnings()

# Build large PDF (~2200 glyphs, fontsize 8 uniform)
doc = pymupdf.open()
page = doc.new_page(width=595, height=842)
base = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
for i in range(20):
    line = (base * 4)[:110]
    page.insert_text((30, 50 + i * 20), line, fontsize=8)
pdf = doc.tobytes(); doc.close()
print(f"pdf: {len(pdf)} bytes")

r = requests.post(f"{BASE}/auth/login",
    json={"email":"admin@nyaraka.local","password":"ChangeMe123!"}, verify=False)
r.raise_for_status()
H = {"Authorization": f"Bearer {r.json()['access_token']}"}
print(f"login: ok (token {len(H['Authorization'])-7} chars)")

r = requests.post(f"{BASE}/documents", headers=H,
    files={"file": ("aegis.pdf", pdf, "application/pdf")}, verify=False)
r.raise_for_status()
doc_id = r.json()["id"]
print(f"upload: ok ({doc_id})")

email = f"aegis+{uuid.uuid4().hex[:8]}@example.com"
r = requests.post(f"{BASE}/recipients", headers=H,
    json={"name":"AegisTest","email":email}, verify=False)
r.raise_for_status()
rid = r.json()["id"]
print(f"recipient: ok ({email})")

r = requests.post(f"{BASE}/documents/{doc_id}/distribute", headers=H,
    json={"recipient_ids": [rid], "method": "aegis_freq"}, verify=False)
r.raise_for_status()
did = r.json()["distribution_ids"][0]
print(f"distribute (aegis_freq): ok ({did})")

for i in range(30):
    rows = requests.get(f"{BASE}/documents/{doc_id}/distributions", headers=H, verify=False).json()
    if rows and rows[0]["status"] == "done":
        print(f"mark: ok (poll {i})"); break
    time.sleep(2)
else:
    raise SystemExit("poll timed out")

marked = requests.get(f"{BASE}/download/{did}", headers=H, verify=False).content
print(f"download: ok ({len(marked)} bytes)")

r = requests.post(f"{BASE}/forensics/decode", headers=H,
    files={"file": ("leaked.pdf", marked, "application/pdf")}, verify=False)
r.raise_for_status()
eid = r.json()["evidence_id"]
print(f"evidence submitted: ok ({eid})")

for i in range(30):
    ev = requests.get(f"{BASE}/forensics/evidence/{eid}", headers=H, verify=False).json()
    if ev.get("status") == "done":
        break
    time.sleep(2)

print(f"forensics: confidence={ev['confidence']}")
rcpt = (ev.get("matched_recipient") or {}).get("email")
print(f"matched: {rcpt}")

if ev["confidence"] == "high" and rcpt == email:
    print("\nPROD AEGIS E2E PASS")
else:
    print(f"\nPROD AEGIS E2E FAIL - confidence={ev['confidence']}, matched={rcpt}")
    raise SystemExit(1)
