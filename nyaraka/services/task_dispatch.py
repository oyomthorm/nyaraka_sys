"""Bridge from Flask to Celery: enqueue mark / decode jobs.

Tests use NYARAKA_ASYNC_JOBS=0 to skip queuing, then call .apply() directly.
"""
from nyaraka_worker.tasks.decode import decode_evidence
from nyaraka_worker.tasks.mark import mark_distribution


def enqueue_mark(distribution_ids: list[str]) -> list[str]:
    """Enqueue mark_distribution for each id. Returns task ids."""
    task_ids: list[str] = []
    for did in distribution_ids:
        result = mark_distribution.delay(str(did))
        task_ids.append(result.id)
    return task_ids


def enqueue_decode(evidence_id: str) -> str:
    """Enqueue decode_evidence. Returns task id."""
    result = decode_evidence.delay(str(evidence_id))
    return result.id
