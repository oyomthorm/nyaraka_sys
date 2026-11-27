"""Smoke test for nyaraka.services.ledger.

WARNING: wipes the audit_log table. Run only against a dev database.
"""
from nyaraka.app import create_app
from nyaraka.extensions import db
from nyaraka.models.audit import AuditLog
from nyaraka.services import ledger


def main() -> None:
    app = create_app()
    with app.app_context():
        db.session.execute(db.delete(AuditLog))
        db.session.commit()

        e1 = ledger.write_audit("TEST_ONE", target_type="test", metadata={"n": 1})
        db.session.commit()
        e2 = ledger.write_audit("TEST_TWO", target_type="test", metadata={"n": 2})
        db.session.commit()
        e3 = ledger.write_audit("TEST_THREE", target_type="test", metadata={"n": 3})
        db.session.commit()

        assert e1.prev_hash is None
        assert e2.prev_hash == e1.row_hash
        assert e3.prev_hash == e2.row_hash
        print("chain links: ok")

        bad = ledger.verify_chain()
        assert bad is None, f"unexpected bad row: {bad}"
        print("verify_chain clean: ok")

        row = db.session.get(AuditLog, e2.id)
        row.action = "TAMPERED"
        db.session.flush()
        bad = ledger.verify_chain()
        assert bad == str(e2.id), f"expected {e2.id}, got {bad}"
        print("verify_chain detects tamper: ok")
        db.session.rollback()

        assert ledger.verify_chain() is None
        print("verify_chain post-rollback: ok")


if __name__ == "__main__":
    main()
