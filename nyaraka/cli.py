import click
from flask.cli import AppGroup

nyaraka_cli = AppGroup("nyaraka", help="Nyaraka admin commands.")


@nyaraka_cli.command("ping")
def ping_cmd():
    click.echo("pong")


@nyaraka_cli.command("verify-audit-chain")
@click.option(
    "--since",
    default=None,
    help="ISO timestamp; only raise on tamper at rows created at or after this.",
)
def verify_audit_chain_cmd(since: str | None):
    """Walk the audit chain and verify every row_hash and prev_hash link."""
    from nyaraka.services import ledger

    if since:
        bad, scanned = ledger.verify_chain_since(since)
        if bad is None:
            click.echo(f"Audit chain OK ({scanned} rows since {since}).")
            return
        click.echo(f"Audit chain BROKEN at row id={bad} (since {since})", err=True)
        raise SystemExit(1)

    bad = ledger.verify_chain()
    if bad is None:
        click.echo("Audit chain OK.")
        return
    click.echo(f"Audit chain BROKEN at row id={bad}", err=True)
    raise SystemExit(1)


@nyaraka_cli.command("create-admin")
@click.option("--email", required=True)
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
def create_admin_cmd(email: str, password: str):
    """Create an admin user (idempotent-safe: refuses duplicate email)."""
    from nyaraka.extensions import db
    from nyaraka.models.user import User
    from nyaraka.services import ledger, passwords

    email = email.strip().lower()
    if "@" not in email:
        click.echo(f"invalid email: {email}", err=True)
        raise SystemExit(1)
    if len(password) < 8:
        click.echo("password must be at least 8 characters", err=True)
        raise SystemExit(1)

    existing = db.session.execute(
        db.select(User).where(User.email == email)
    ).scalar_one_or_none()
    if existing:
        click.echo(f"user {email} already exists (id={existing.id})", err=True)
        raise SystemExit(1)

    user = User(
        email=email,
        password_hash=passwords.hash_password(password),
        role="admin",
    )
    db.session.add(user)
    db.session.flush()
    ledger.write_audit(
        "CREATE_ADMIN",
        target_type="user",
        target_id=user.id,
        metadata={"email": email},
    )
    db.session.commit()
    click.echo(f"created admin: {email} (id={user.id})")
