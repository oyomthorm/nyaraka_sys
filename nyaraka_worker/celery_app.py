"""Celery application - filesystem broker for Windows dev.

No Redis required. Files are dropped into .celery/broker/ and picked up by
a worker process started with:

    celery -A nyaraka_worker.celery_app.celery_app worker --pool=solo --loglevel=info

--pool=solo is required on Windows: the prefork pool does not work there.

For tests, tasks are invoked synchronously via .apply() - no worker needed.
"""
from pathlib import Path

from celery import Celery

_BASE = Path(__file__).resolve().parent.parent
_CELERY_DIR = _BASE / ".celery"

for _sub in ("broker", "processed", "results"):
    (_CELERY_DIR / _sub).mkdir(parents=True, exist_ok=True)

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
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    imports=(
        "nyaraka_worker.tasks.mark",
        "nyaraka_worker.tasks.decode",
    ),
)
