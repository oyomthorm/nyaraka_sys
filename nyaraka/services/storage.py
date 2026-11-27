"""File storage abstraction for Nyaraka.

Layout (relative to NYARAKA_STORAGE_ROOT, default: ./storage):

    masters/<sha256>       - original uploads
    distributed/<sha256>   - per-recipient watermarked copies
    evidence/<sha256>      - leaked files submitted for decoding

Files are content-addressed by SHA-256, so writes are idempotent.
The backend is intentionally simple (local filesystem). A future
S3/MinIO backend can be dropped in behind the same interface.
"""
import os
from pathlib import Path

from nyaraka.utils.hashing import sha256_bytes

_BUCKETS = ("masters", "distributed", "evidence")


def root() -> Path:
    """Return the storage root directory (env-overridable)."""
    default = Path(__file__).resolve().parent.parent.parent / "storage"
    return Path(os.environ.get("NYARAKA_STORAGE_ROOT", default))


def _ensure_dirs() -> None:
    for bucket in _BUCKETS:
        (root() / bucket).mkdir(parents=True, exist_ok=True)


def put(bucket: str, data: bytes) -> tuple[str, str]:
    """Write bytes into a bucket, keyed by content hash.

    Returns (uri, sha256). If the file already exists (same content),
    returns immediately without rewriting - write is idempotent.

    uri format: "<bucket>/<sha256>"
    """
    if bucket not in _BUCKETS:
        raise ValueError(f"unknown bucket: {bucket}")
    _ensure_dirs()
    digest = sha256_bytes(data)
    rel = f"{bucket}/{digest}"
    target = root() / rel
    if target.exists():
        return rel, digest
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)  # atomic on same filesystem
    return rel, digest


def get_bytes(uri: str) -> bytes:
    """Read the file at uri (must be a relative path inside root)."""
    return (root() / uri).read_bytes()


def path_of(uri: str) -> Path:
    """Return the absolute filesystem path of a stored uri."""
    return root() / uri


def exists(uri: str) -> bool:
    """Return True iff the uri resolves to an existing file."""
    return (root() / uri).is_file()
