import pathlib
p = pathlib.Path("nyaraka/blueprints/distribution.py")
text = p.read_text(encoding="utf-8")

old = """    for r in recipients:
        payload_bytes = fingerprint.build(
            recipient_id=r.id,
            document_id=doc.id,
            doc_hash=doc.original_hash,
        )
        dist = Distribution(
            document_id=doc.id,
            recipient_id=r.id,
            fingerprint_payload=payload_bytes.hex(),
            marking_method=method_name,
            status="pending",
        )
        db.session.add(dist)
        created.append(dist)"""

new = """    for r in recipients:
        # Placeholder - worker replaces with real AEAD-built payload.
        # See docs/design/distribution-flow.md step 1 and security.md section 3:
        # web must never hold NYARAKA_MASTER_KEY.
        placeholder = f"pending:{r.id}:{doc.id}"
        dist = Distribution(
            document_id=doc.id,
            recipient_id=r.id,
            fingerprint_payload=placeholder,
            marking_method=method_name,
            status="pending",
        )
        db.session.add(dist)
        created.append(dist)"""

if old not in text:
    print("PATTERN NOT FOUND - manual edit needed")
else:
    p.write_text(text.replace(old, new), encoding="utf-8")
    print("distribution.py patched: placeholder replaces build")