"""Concurrency smoke test for the audit chain.

Spawns N threads, each writing M rows via write_audit(). Before the advisory
lock fix, this would periodically fork the chain (two threads pick the same
prev_hash). After the fix, verify_chain() must return None.

Note: this test appends rows to the existing chain and does NOT clean up.
Cleanup would break the chain link from the removed row to the next one.
The probe rows are identifiable by action="CONCURRENCY_PROBE" and are
harmless for subsequent verify_chain() calls.
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nyaraka.app import create_app
from nyaraka.extensions import db
from nyaraka.models import AuditLog
from nyaraka.services import ledger

N_THREADS = 8
N_ROWS = 5
EXPECTED = N_THREADS * N_ROWS


def _write_batch(thread_id, app):
    with app.app_context():
        db.session.remove()
        try:
            for i in range(N_ROWS):
                ledger.write_audit(
                    "CONCURRENCY_PROBE",
                    metadata={"thread": thread_id, "i": i},
                )
                db.session.commit()
        finally:
            db.session.remove()


def main():
    app = create_app()
    app.config["TESTING"] = True

    with app.app_context():
        baseline = db.session.query(AuditLog).count()
    print("baseline rows: " + str(baseline))

    with ThreadPoolExecutor(max_workers=N_THREADS) as pool:
        futures = [pool.submit(_write_batch, i, app) for i in range(N_THREADS)]
        for f in futures:
            f.result()

    with app.app_context():
        after = db.session.query(AuditLog).count()
        ok = ledger.verify_chain()

    written = after - baseline
    print("rows written: " + str(written) + " (expected " + str(EXPECTED) + ")")
    assert written == EXPECTED, (written, EXPECTED)
    assert ok is None, "audit chain forked at row " + str(ok)
    print("concurrency smoke: PASS (" + str(EXPECTED) + " concurrent writes serialized)")


if __name__ == "__main__":
    main()

