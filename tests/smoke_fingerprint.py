"""Smoke test for nyaraka.services.fingerprint.

Proves the T1/T2/T3/T4 mitigations from docs/watermarking.md 4.1.
"""
import os
from uuid import uuid4

from nyaraka.services import fingerprint

DOC_HASH = "ab" * 32  # deterministic 64-hex sha256 stand-in


def _reset_key() -> str:
    if not os.environ.get("NYARAKA_MASTER_KEY"):
        os.environ["NYARAKA_MASTER_KEY"] = "11" * 32
    return os.environ["NYARAKA_MASTER_KEY"]


def main() -> None:
    _reset_key()

    # ---- length
    rid, did = uuid4(), uuid4()
    p = fingerprint.build(rid, did, DOC_HASH)
    assert len(p) == fingerprint.PAYLOAD_LEN == 76, len(p)
    print(f"length: ok ({len(p)} bytes)")

    # ---- roundtrip
    parsed = fingerprint.parse(p)
    assert parsed is not None
    assert parsed.recipient_id == rid
    assert parsed.document_id == did
    assert parsed.doc_hash_prefix == bytes.fromhex(DOC_HASH)[:8]
    assert parsed.signed_ts > 1_600_000_000
    print("roundtrip: ok")

    # ---- T2: no magic prefix, no readable UUID
    assert b"NYR" not in p
    assert b"NYR1" not in p
    assert rid.hex.encode() not in p
    assert rid.bytes not in p[:48]
    assert p[0:3] != b"NYR"
    print("T2 no-magic-bytes: ok")

    # ---- T1: recipient cannot decode without key
    original_key = os.environ["NYARAKA_MASTER_KEY"]
    os.environ["NYARAKA_MASTER_KEY"] = "22" * 32  # attacker guesses
    try:
        assert fingerprint.parse(p) is None
        print("T1 wrong-key cannot decode: ok")
    finally:
        os.environ["NYARAKA_MASTER_KEY"] = original_key

    # ---- T3/T4: tampered payload fails AEAD
    for i in (0, 30, 60, len(p) - 1):
        t = bytearray(p)
        t[i] ^= 0x01
        assert fingerprint.parse(bytes(t)) is None, i
    print("T3/T4 tamper rejected: ok")

    # ---- nonce randomness: same inputs, different ciphertext
    p2 = fingerprint.build(rid, did, DOC_HASH)
    assert p != p2
    assert fingerprint.parse(p2).recipient_id == rid
    print("nonce randomness: ok")

    # ---- different recipient -> different payload
    p3 = fingerprint.build(uuid4(), did, DOC_HASH)
    assert p3 != p
    print("distinct recipients: ok")

    # ---- bad doc_hash rejected
    try:
        fingerprint.build(rid, did, "short")
        raise AssertionError("expected ValueError")
    except ValueError:
        print("bad doc_hash rejected: ok")

    # ---- bad payload length returns None (not crash)
    assert fingerprint.parse(b"") is None
    assert fingerprint.parse(b"x" * 10) is None
    print("bad length returns None: ok")


if __name__ == "__main__":
    main()
