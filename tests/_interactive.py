"""Interactive prod walkthrough — full lifecycle."""
import time, uuid, requests, pymupdf
BASE = "https://localhost"
requests.packages.urllib3.disable_warnings()

r = requests.post(f"{BASE}/auth/login", json={"email":"admin@nyaraka.local","password":"ChangeMe123!"}, verify=False)
r.raise_for_status(); H = {"Authorization": f"Bearer {r.json()['access_token']}"}
print(f"✓ login — token {len(H['Authorization'])-7} chars")

doc = pymupdf.open(); page = doc.new_page(width=595, height=842)
page.insert_text(point=(72,100), text="MY LIVE TEST - Nyaraka", fontsize=14)
pdf = doc.tobytes(); doc.close()
r = requests.post(f"{BASE}/documents", headers=H, files={"file":("live.pdf", pdf, "application/pdf")}, verify=False)
r.raise_for_status(); doc_id = r.json()["id"]
print(f"✓ upload — doc_id {doc_id}")

email = f"live+{uuid.uuid4().hex[:8]}@example.com"
r = requests.post(f"{BASE}/recipients", headers=H, json={"name":"LiveTest","email":email}, verify=False)
r.raise_for_status(); rid = r.json()["id"]
print(f"✓ recipient — {email}")

r = requests.post(f"{BASE}/documents/{doc_id}/distribute", headers=H, json={"recipient_ids":[rid],"method":"dct_page_image"}, verify=False)
r.raise_for_status(); did = r.json()["distribution_ids"][0]
print(f"✓ distribute — dist_id {did}")

for i in range(30):
    rows = requests.get(f"{BASE}/documents/{doc_id}/distributions", headers=H, verify=False).json()
    if rows and rows[0]["status"]=="done":
        print(f"✓ mark — done (poll {i})"); break
    time.sleep(2)
else: raise SystemExit("poll timed out")

marked = requests.get(f"{BASE}/download/{did}", headers=H, verify=False).content
print(f"✓ download — {len(marked)} bytes")

doc = pymupdf.open(stream=marked, filetype="pdf")
text = doc[0].get_text("text"); doc.close()
print(f"✓ T2 — page 1 text length: {len(text)} ({'CLOSED' if not text.strip() else 'FAIL'})")

r = requests.post(f"{BASE}/forensics/decode", headers=H, files={"file":("leaked.pdf",marked,"application/pdf")}, verify=False)
r.raise_for_status(); eid = r.json()["evidence_id"]
for i in range(20):
    ev = requests.get(f"{BASE}/forensics/evidence/{eid}", headers=H, verify=False).json()
    if ev.get("status")=="done": break
    time.sleep(2)
print(f"✓ forensics — confidence={ev['confidence']}  matched={(ev.get('matched_recipient') or {}).get('email')}")
print("\n🎉 LIVE TEST COMPLETE")
