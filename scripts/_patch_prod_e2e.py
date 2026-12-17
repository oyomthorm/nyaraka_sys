import pathlib
p = pathlib.Path("tests/_prod_e2e.py")
text = p.read_text(encoding="utf-8")

old = '''    # 4. Recipient
    r = requests.post(
        f"{BASE}/recipients",
        headers=H,
        json={"name": "ProdTest", "email": "prodtest@example.com"},
        verify=SSL, timeout=TIMEOUT,
    )
    r.raise_for_status()
    rid = r.json()["id"]
    print(f"recipient_id: {rid}")'''

new = '''    # 4. Recipient (unique email each run so re-runs are idempotent)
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
    print(f"recipient_id: {rid} ({rcpt_email})")'''

if old not in text:
    print("PATTERN NOT FOUND - manual edit needed")
else:
    p.write_text(text.replace(old, new), encoding="utf-8")
    print("_prod_e2e.py patched: unique recipient email")