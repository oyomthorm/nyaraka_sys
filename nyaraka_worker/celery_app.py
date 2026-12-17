"""Celery application — broker is env-driven.

NYARAKA_CELERY_BROKER set (prod):   Redis broker + backend.
NYARAKA_CELERY_BROKER unset (dev):  filesystem broker in ./.celery/.

Filesystem broker (dev, Windows-friendly): files are dropped into
.celery/broker/ and picked up by a worker process started with:

    celery -A nyaraka_worker.celery_app.celery_app worker --pool=solo --loglevel=info

--pool=solo is required on Windows: the prefork pool does not work there.

For tests, tasks are invoked synchronously via .apply() - no worker needed.
"""
import os
from pathlib import Path

from celery import Celery
from celery.schedules import crontab

_BASE = Path(__file__).resolve().parent.parent
_CELERY_DIR = _BASE / ".celery"

for _sub in ("broker", "processed", "results"):
    (_CELERY_DIR / _sub).mkdir(parents=True, exist_ok=True)

_REDIS_BROKER = os.environ.get("NYARAKA_CELERY_BROKER")

if _REDIS_BROKER:
    celery_app = Celery(
        "nyaraka",
        broker=_REDIS_BROKER,
        backend=_REDIS_BROKER,
    )
else:
    celery_app = Celery(
        "nyaraka",
        broker="filesystem://",
        backend=f"file:///{_CELERY_DIR.as_posix()}/results",
    )
    celery_app.conf.update(
        broker_transport_options={
            "data_folder_in": str(_CELERY_DIR / "broker"),
            "data_folder_out": str(_CELERY_DIR / "broker"),
            "processed_folder": str(_CELERY_DIR / "processed"),
        },
    )

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    imports=(
        "nyaraka_worker.tasks.mark",
        "nyaraka_worker.tasks.decode",
        "nyaraka_worker.tasks.periodic",
    ),
)

celery_app.conf.beat_schedule = {
    "verify-audit-chain-nightly": {
        "task": "nyaraka.verify_audit_chain",
        "schedule": crontab(hour=2, minute=0),
    },
    "purge-old-evidence-nightly": {
        "task": "nyaraka.purge_old_evidence",
        "schedule": crontab(hour=3, minute=0),
        "kwargs": {"days": 730},
    },
}
