"""Smoke test: Celery Beat schedule + periodic tasks."""
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

os.environ.setdefault("NYARAKA_MASTER_KEY", "11" * 32)

from nyaraka.app import create_app
from nyaraka.extensions import db
from nyaraka.models.evidence import Evidence
from nyaraka.services import ledger, storage
from nyaraka_worker.celery_app import celery_app
from nyaraka_worker.tasks.periodic import (
    purge_old_evidence_task,
    verify_audit_chain_periodic,
)


def main() -> None:
    # 1. Schedule defined
    sched = celery_app.conf.beat_schedule
    assert "verify-audit-chain-nightly" in sched, sched.keys()
    assert "purge-old-evidence-nightly" in sched, sched.keys()
    assert sched["verify-audit-chain-nightly"]["task"] == "nyaraka.verify_audit_chain"
    assert sched["purge-old-evidence-nightly"]["task"] == "nyaraka.purge_old_evidence"
    assert sched["purge-old-evidence-nightly"]["kwargs"] == {"days": 730}
    print("beat_schedule: ok (2 entries)")

    # 2. verify_audit_chain runs and returns ok on current chain
    r = verify_audit_chain_periodic.apply().get()
    assert r["ok"] is True, r
    assert r["broken_row_id"] is None, r
    print("verify_audit_chain: ok (chain intact)")

    # 3. purge with a huge cutoff deletes nothing
    r2 = purge_old_evidence_task.apply(kwargs={"days": 99999}).get()
    assert r2["evidence_rows_deleted"] == 0, r2
    assert r2["distributed_files_purged"] == 0, r2
    print("purge_old_evidence (99999 days): ok (0 deleted)")

    # 4. purge with a real old evidence row actually deletes it
    app = create_app()
    with app.app_context():
        uri, sha = storage.put("evidence", b"%PDF-1.4\n%old test evidence\n%%EOF\n")
        ev = Evidence(
            id=uuid4(),
            storage_uri=uri,
            confidence="none",
            report={},
            created_at=datetime.now(timezone.utc) - timedelta(days=800),
        )
        db.session.add(ev)
        db.session.commit()
        ev_id = ev.id

    r3 = purge_old_evidence_task.apply(kwargs={"days": 730}).get()
    assert r3["evidence_rows_deleted"] >= 1, r3
    n = r3["evidence_rows_deleted"]
    print(f"purge_old_evidence (730 days): ok (deleted {n})")

    # 5. the old row + file are gone
    with app.app_context():
        assert db.session.get(Evidence, ev_id) is None
    assert not storage.path_of(uri).is_file()
    print("purge verification: ok (row + file removed)")

    # 6. audit chain still intact after purge audit row
    with app.app_context():
        bad = ledger.verify_chain()
        assert bad is None, f"chain broken at {bad}"
    print("audit chain after purge: ok")


if __name__ == "__main__":
    main()
