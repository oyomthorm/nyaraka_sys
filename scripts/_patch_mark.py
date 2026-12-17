import pathlib
p = pathlib.Path("nyaraka_worker/tasks/mark.py")
text = p.read_text(encoding="utf-8")

old = """        try:
            payload_bytes = bytes.fromhex(dist.fingerprint_payload)
        except ValueError:
            return _fail(distribution_id, "stored payload is not hex")"""

new = """        # Worker-side fingerprint.build. Web creates rows with a placeholder
        # (see distribution.py and security.md section 3: web must never
        # hold NYARAKA_MASTER_KEY).
        if dist.fingerprint_payload.startswith("pending:"):
            payload_bytes = fingerprint.build(
                recipient_id=dist.recipient_id,
                document_id=dist.document_id,
                doc_hash=doc.original_hash,
            )
            dist.fingerprint_payload = payload_bytes.hex()
        else:
            try:
                payload_bytes = bytes.fromhex(dist.fingerprint_payload)
            except ValueError:
                return _fail(distribution_id, "stored payload is not hex")"""

if old not in text:
    print("PATTERN NOT FOUND - manual edit needed")
else:
    p.write_text(text.replace(old, new), encoding="utf-8")
    print("mark.py patched: worker builds from placeholder")