"""Per-recipient fingerprint payloads: opaque, encrypted, authenticated.

Threat model (see docs/watermarking.md 4.1):

  T1 - recipient reads their own mark        -> payload is AEAD-encrypted
  T2 - detection of Nyaraka marking          -> no magic prefix, no version tag
  T3 - stripping the mark before leaking     -> payload carries doc_hash_prefix
  T4 - forging another recipient's mark      -> AEAD tag requires master key

Wire format (binary, 76 bytes):

    [ nonce (12) ] [ AES-GCM ciphertext+tag (64) ]

Plaintext format (48 bytes, all big-endian):

    recipient_id (16) | document_id (16) | signed_ts_s (8) | doc_hash_prefix (8)

No plaintext magic bytes. No version tag. Nothing on the wire identifies
Nyaraka. A recipient who extracts the mark sees random bytes.

Cipher: AES-256-GCM (via cryptography.hazmat AESGCM).
Key: NYARAKA_MASTER_KEY env var, 32 bytes hex-decoded.
"""
import os
from datetime import datetime, timezone
from typing import NamedTuple
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_LEN = 12
TAG_LEN = 16
PLAINTEXT_LEN = 48
PAYLOAD_LEN = NONCE_LEN + PLAINTEXT_LEN + TAG_LEN  # 76


class ParsedFingerprint(NamedTuple):
    recipient_id: UUID
    document_id: UUID
    signed_ts: int
    doc_hash_prefix: bytes


def _key() -> bytes:
    """Return the 32-byte master key from NYARAKA_MASTER_KEY.

    Raises RuntimeError on missing / malformed config. This is intentional:
    a running worker with no key is a misconfiguration, not a "not-found" case.
    """
    hexkey = os.environ.get("NYARAKA_MASTER_KEY")
    if not hexkey:
        raise RuntimeError("NYARAKA_MASTER_KEY is not set")
    try:
        raw = bytes.fromhex(hexkey)
    except ValueError as e:
        raise RuntimeError("NYARAKA_MASTER_KEY is not valid hex") from e
    if len(raw) != 32:
        raise RuntimeError("NYARAKA_MASTER_KEY must be 32 bytes (64 hex chars)")
    return raw


def build(
    recipient_id: UUID,
    document_id: UUID,
    doc_hash: str,
    signed_ts: int | None = None,
) -> bytes:
    """Build an opaque fingerprint payload for one distribution.

    signed_ts defaults to the current UTC time in whole seconds. It is
    advisory (used to disambiguate same-recipient duplicates); the
    authoritative timestamp lives on the Distribution row.
    """
    if len(doc_hash) != 64:
        raise ValueError("doc_hash must be 64 hex chars (sha256)")
    try:
        h = bytes.fromhex(doc_hash)
    except ValueError as e:
        raise ValueError("doc_hash must be hex") from e

    ts = int(signed_ts if signed_ts is not None else datetime.now(timezone.utc).timestamp())
    plaintext = (
        recipient_id.bytes
        + document_id.bytes
        + ts.to_bytes(8, "big")
        + h[:8]
    )
    assert len(plaintext) == PLAINTEXT_LEN

    nonce = os.urandom(NONCE_LEN)
    ct = AESGCM(_key()).encrypt(nonce, plaintext, b"")
    assert len(ct) == PLAINTEXT_LEN + TAG_LEN
    return nonce + ct


def parse(payload: bytes) -> ParsedFingerprint | None:
    """Decode a fingerprint payload.

    Returns None if the payload is the wrong length or the AEAD tag does not
    verify (i.e., it is not ours, was tampered with, or a different key
    produced it). Raises RuntimeError if the master key is not configured -
    that is a caller bug, not a "not found" case.
    """
    if len(payload) != PAYLOAD_LEN:
        return None
    key = _key()
    nonce = payload[:NONCE_LEN]
    ct = payload[NONCE_LEN:]
    try:
        pt = AESGCM(key).decrypt(nonce, ct, b"")
    except InvalidTag:
        return None
    if len(pt) != PLAINTEXT_LEN:
        return None
    return ParsedFingerprint(
        recipient_id=UUID(bytes=pt[0:16]),
        document_id=UUID(bytes=pt[16:32]),
        signed_ts=int.from_bytes(pt[32:40], "big"),
        doc_hash_prefix=pt[40:48],
    )
