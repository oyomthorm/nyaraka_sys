"""Append-only audit ledger with a hash chain.

Every entry commits to the previous entry via prev_hash, forming a
tamper-evident chain. This is the evidence layer of Nyaraka - if it is
compromised, attribution stops being defensible.

Concurrency model (v1.1): write_audit() takes a Postgres transaction-scoped
advisory lock (pg_advisory_xact_lock) before reading the previous row. This
serializes all audit writes across concurrent workers. The lock is released
automatically when the surrounding transaction commits or rolls back.

Why advisory lock and not SELECT ... FOR UPDATE:
  - Handles the empty-chain (genesis) case without a special path.
  - Handles multiple write_audit calls inside the same transaction.
  - Zero schema changes.
  - Cost: one extra round-trip per write; negligible vs. the insert.

Key stability: AUDIT_CHAIN_LOCK_KEY is a magic bigint. If you change it,
in-flight writers using the old key race with new writers using the new key.
Do NOT change without draining all workers first.
"""
from uuid import UUID

from nyaraka.extensions import db
from nyaraka.models.audit import AuditLog
from nyaraka.utils import hashing

# Stable 63-bit lock key derived from ASCII "nyaraka_audit_v1".
# Chosen arbitrarily; the only requirement is that it stays constant.
AUDIT_CHAIN_LOCK_KEY = 0x6E796172616B615F & 0x7FFFFFFFFFFFFFFF


def _row_payload(
    *,
    actor_id: UUID | None,
    action: str,
    target_type: str | None,
    target_id: UUID | None,
    metadata: dict | None,
    prev_hash: str | None,
) -> dict:
    """Canonical structure committed to by row_hash.

    Both writer and verifier must build the payload identically.
    """
    return {
        "actor_id": str(actor_id) if actor_id else None,
        "action": action,
        "target_type": target_type,
        "target_id": str(target_id) if target_id else None,
        "metadata": metadata or {},
        "prev_hash": prev_hash,
    }


def _acquire_chain_lock() -> None:
    """Take the Postgres transaction-scoped advisory lock.

    No-op on non-Postgres dialects (defensive, not expected in practice).
    """
    bind = db.session.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    db.session.execute(
        db.text("SELECT pg_advisory_xact_lock(:k)"),
        {"k": AUDIT_CHAIN_LOCK_KEY},
    )


def write_audit(
    action: str,
    *,
    actor_id: UUID | None = None,
    target_type: str | None = None,
    target_id: UUID | None = None,
    metadata: dict | None = None,
) -> AuditLog:
    """Append one entry to the audit chain.

    Returns the flushed (not committed) AuditLog instance. Caller is
    responsible for committing the surrounding transaction.
    """
    _acquire_chain_lock()

    prev = db.session.execute(
        db.select(AuditLog).order_by(AuditLog.id.desc()).limit(1)
    ).scalar_one_or_none()
    prev_hash = prev.row_hash if prev else None

    payload = _row_payload(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata=metadata,
        prev_hash=prev_hash,
    )
    row_hash = hashing.sha256_json(payload)

    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata_=metadata,
        prev_hash=prev_hash,
        row_hash=row_hash,
    )
    db.session.add(entry)
    db.session.flush()
    return entry


def verify_chain() -> str | None:
    """Walk the full audit chain and verify integrity.

    Returns None if the chain is intact, or the string id of the first
    row whose recomputed hash or prev_hash link does not match.
    """
    rows = db.session.execute(
        db.select(AuditLog).order_by(AuditLog.id.asc())
    ).scalars().all()

    expected_prev: str | None = None
    for row in rows:
        payload = _row_payload(
            actor_id=row.actor_id,
            action=row.action,
            target_type=row.target_type,
            target_id=row.target_id,
            metadata=row.metadata_,
            prev_hash=expected_prev,
        )
        expected_hash = hashing.sha256_json(payload)

        if expected_hash != row.row_hash:
            return str(row.id)
        if expected_prev != row.prev_hash:
            return str(row.id)

        expected_prev = row.row_hash

    return None

