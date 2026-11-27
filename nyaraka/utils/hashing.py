"""File and JSON hashing helpers used across Nyaraka.

All functions are pure and dependency-free (stdlib only).
"""
import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase hex SHA-256 of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path, chunk_size: int = 1 << 20) -> str:
    """Stream a file through SHA-256. Safe for large PDFs."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(obj: Any) -> str:
    """Deterministic JSON: sorted keys, compact separators.

    Used for computing stable hashes over dicts (audit chain, payloads).
    UUIDs / datetimes are coerced to strings via default=str; callers should
    prefer passing already-JSON-safe structures to avoid ambiguity.
    """
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )


def sha256_json(obj: Any) -> str:
    """SHA-256 of the canonical JSON representation of obj."""
    return sha256_bytes(canonical_json(obj).encode("utf-8"))
