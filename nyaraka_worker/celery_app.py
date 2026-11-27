"""Celery application for Nyaraka data-plane tasks.

Broker selection:
  - NYARAKA_CELERY_BROKER=redis  -> REDIS_URL (or NYARAKA_REDIS_URL) is required.
  - default (unset or filesystem) -> filesystem broker under ./.celery/broker.

The filesystem broker keeps the native Windows dev flow running without Redis.
The Redis broker is used by docker-compose.
"""
from __future__ import annotations

import os
from pathlib import Path

from celery import Celery

_BROKER_MODE = os.environ.get("NYARAKA_CELERY_BROKER", "filesystem").lower()

_INCLUDES = [
    "nyaraka_worker.tasks.mark",
    "nyaraka_worker.tasks.decode",
]

_COMMON_CONF = dict(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    result_extended=True,
)

if _BROKER_MODE == "redis":
    _redis_url = os.environ.get("NYARAKA_REDIS_URL") or os.environ.get("REDIS_URL")
    if not _redis_url:
        raise RuntimeError(
            "NYARAKA_CELERY_BROKER=redis but REDIS_URL/NYARAKA_REDIS_URL is unset"
        )
    celery_app = Celery(
        "nyaraka_worker",
        broker=_redis_url,
        backend=_redis_url,
        include=_INCLUDES,
    )
    celery_app.conf.update(result_expires=3600, **_COMMON_CONF)
else:
    BROKER_DIR = Path(os.environ.get("NYARAKA_CELERY_BROKER_DIR", "./.celery/broker")).resolve()
    RESULT_DIR = Path(os.environ.get("NYARAKA_CELERY_RESULT_DIR", "./.celery/results")).resolve()
    BROKER_DIR.mkdir(parents=True, exist_ok=True)
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    celery_app = Celery(
        "nyaraka_worker",
        broker="filesystem://",
        backend="file:///" + RESULT_DIR.as_posix(),
        include=_INCLUDES,
    )
    celery_app.conf.update(
        broker_transport_options={
            "data_folder_in": BROKER_DIR.as_posix(),
            "data_folder_out": BROKER_DIR.as_posix(),
        },
        **_COMMON_CONF,
    )

