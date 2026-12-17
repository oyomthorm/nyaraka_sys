"""Prometheus metrics endpoint.

GET /metrics — admin JWT required. Prometheus text exposition format (v0.0.4).

Metrics are DB-derived gauges queried fresh on each scrape. No per-worker
counters, so multi-worker gunicorn returns consistent values.
"""
from flask import Blueprint, Response
from prometheus_client import Gauge, generate_latest, CONTENT_TYPE_LATEST

from nyaraka.middleware.rbac import require_role
from nyaraka.models.distribution import Distribution
from nyaraka.models.document import Document
from nyaraka.models.evidence import Evidence
from nyaraka.models.recipient import Recipient
from nyaraka.services import ledger

bp = Blueprint("metrics", __name__)

# Module-level gauges — registered once on import.
G_DOCUMENTS = Gauge(
    "nyaraka_documents_total",
    "Total documents in the ledger",
)
G_RECIPIENTS = Gauge(
    "nyaraka_recipients_total",
    "Total recipients in the ledger",
)
G_DISTRIBUTIONS = Gauge(
    "nyaraka_distributions_total",
    "Distributions by status",
    ["status"],
)
G_EVIDENCE = Gauge(
    "nyaraka_evidence_total",
    "Evidence rows by confidence verdict",
    ["confidence"],
)
G_CHAIN = Gauge(
    "nyaraka_audit_chain_ok",
    "1 if audit hash chain is intact, 0 if broken",
)


@bp.route("/metrics", methods=["GET"])
@require_role("admin")
def metrics():
    """Prometheus exposition endpoint. Admin JWT required."""
    G_DOCUMENTS.set(Document.query.count())
    G_RECIPIENTS.set(Recipient.query.count())

    for status in ("pending", "done", "failed"):
        G_DISTRIBUTIONS.labels(status=status).set(
            Distribution.query.filter_by(status=status).count()
        )

    for conf in ("high", "medium", "low", "none"):
        G_EVIDENCE.labels(confidence=conf).set(
            Evidence.query.filter_by(confidence=conf).count()
        )

    G_CHAIN.set(1 if ledger.verify_chain() is None else 0)

    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
