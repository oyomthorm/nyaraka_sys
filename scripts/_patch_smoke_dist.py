import pathlib
p = pathlib.Path("tests/smoke_distribution.py")
text = p.read_text(encoding="utf-8")

old = """        for d in rows:
            raw = bytes.fromhex(d.fingerprint_payload)
            parsed = fingerprint.parse(raw)
            assert parsed is not None
            assert str(parsed.recipient_id) == str(d.recipient_id)
            assert str(parsed.document_id) == str(d.document_id)
            assert d.fingerprint_payload not in seen_payloads
            seen_payloads.add(d.fingerprint_payload)"""

new = """        for d in rows:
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
                assert str(parsed.document_id) == str(d.document_id)"""

if old not in text:
    print("PATTERN NOT FOUND - manual edit needed")
else:
    p.write_text(text.replace(old, new), encoding="utf-8")
    print("smoke_distribution.py patched: placeholder-aware")