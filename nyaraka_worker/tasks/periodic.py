"""Periodic tasks — scheduled via Celery Beat.

Beat dispatches on schedule; workers execute. Both tasks are idempotent.

Schedules (celery_app.conf.beat_schedule):
  - nyaraka.verify_audit_chain  - 02:00 UTC nightly
  - nyaraka.purge_old_evidence  - 03:00 UTC nightly (days=730)
"""
from datetime import datetime, timedelta, timezone

from nyaraka.extensions import db
from nyaraka.models.distribution import Distribution
from nyaraka.models.evidence import Evidence
from nyaraka.services import ledger, storage
from nyaraka_worker.celery_app import celery_app
from nyaraka_worker.runtime import get_flask_app


@celery_app.task(name="nyaraka.verify_audit_chain")
def verify_audit_chain_periodic() -> dict:
    """Walk the audit hash chain.

    Returns:
      {"ok": True, "broken_row_id": None}     - chain intact
      {"ok": False, "broken_row_id": "<id>"}  - chain broken at this row

    No audit row is written on failure - writing to a broken chain would
    mutate the evidence. Alerting: task result visible in Flower + stdout.
    """
    app = get_flask_app()
    with app.app_context():
        bad = ledger.verify_chain()
        if bad is None:
            print("[periodic] audit chain OK")
            return {"ok": True, "broken_row_id": None}
        print(f"[periodic] AUDIT CHAIN BROKEN at row {bad}")
        return {"ok": False, "broken_row_id": str(bad)}


@celery_app.task(name="nyaraka.purge_old_evidence")
def purge_old_evidence_task(days: int = 730) -> dict:
    """Delete evidence rows and distributed files older than `days`.

    Retention policy (database-schema.md section 8):
      - evidence:         2 years (purge after investigation closes)
      - distributed files: 2 years (matches evidence retention)
      - documents / distributions / audit_log: indefinite (untouched)

    NOTE: an open investigation older than 2 years must be manually flagged
    before this runs. This task unconditionally purges by age.

    Writes one EVIDENCE_PURGED audit row with the purge counts.
    """
    app = get_flask_app()
    with app.app_context():
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        old_evidence = Evidence.query.filter(Evidence.created_at < cutoff).all()
        ev_count = 0
        for ev in old_evidence:
            try:
                path = storage.path_of(ev.storage_uri)
                if path.is_file():
                    path.unlink()
            except Exception as e:
                print(f"[periodic] evidence file delete failed: {e}")
            db.session.delete(ev)
            ev_count += 1

        old_dists = Distribution.query.filter(
            Distribution.distributed_at.isnot(None),
            Distribution.distributed_at < cutoff,
        ).all()
        files_count = 0
        for d in old_dists:
            if d.watermarked_uri:
                try:
                    path = storage.path_of(d.watermarked_uri)
                    if path.is_file():
                        path.unlink()
                        files_count += 1
                except Exception as e:
                    print(f"[periodic] distributed file delete failed: {e}")

        ledger.write_audit(
            "EVIDENCE_PURGED",
            actor_id=None,
            target_type="evidence",
            target_id=None,
            metadata={
                "evidence_rows_deleted": ev_count,
                "distributed_files_purged": files_count,
                "cutoff_days": days,
            },
        )
        db.session.commit()

        print(f"[periodic] purged {ev_count} evidence rows, {files_count} files")
        return {
            "evidence_rows_deleted": ev_count,
            "distributed_files_purged": files_count,
            "cutoff_days": days,
        }
