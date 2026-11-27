"""Dispatch Celery tasks from the control plane (filesystem broker in dev).

Lazily imports the worker package so that the control plane does not require a
running broker just to import this module.

Disabling: when running under Flask TESTING (``app.testing is True``) or when
the env var ``NYARAKA_CELERY_DISABLED=1`` is set, enqueue becomes a no-op.
This keeps the dev broker clean during test runs without changing any
call site. Production (or the manual live demo) leaves both unset.
"""
from __future__ import annotations

import os


def _tasks_disabled() -> bool:
    if os.environ.get("NYARAKA_CELERY_DISABLED") == "1":
        return True
    try:
        from flask import current_app
    except Exception:
        return False
    try:
        if current_app and current_app.testing:
            return True
    except Exception:
        pass
    return False


def _worker_tasks():
    from nyaraka_worker.tasks import decode as decode_tasks
    from nyaraka_worker.tasks import mark as mark_tasks
    return mark_tasks, decode_tasks


def enqueue_mark(distribution_ids):
    ids = [str(x) for x in distribution_ids]
    if not ids or _tasks_disabled():
        return []
    mark_tasks, _ = _worker_tasks()
    out = []
    for did in ids:
        r = mark_tasks.mark_distribution.delay(did)
        out.append(r.id)
    return out


def enqueue_decode(evidence_id):
    if _tasks_disabled():
        return None
    _, decode_tasks = _worker_tasks()
    r = decode_tasks.decode_evidence.delay(str(evidence_id))
    return r.id

