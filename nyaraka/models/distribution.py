from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from nyaraka.models.base import Base, TimestampMixin, UUIDMixin


class Distribution(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "distributions"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "recipient_id",
            name="uq_dist_doc_recipient",
        ),
    )

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipient_id: Mapped[UUID] = mapped_column(
        ForeignKey("recipients.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fingerprint_payload: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        index=True,
        comment="hex-encoded opaque payload (see fingerprint.py)",
    )
    marking_method: Mapped[str] = mapped_column(String(64), nullable=False)
    watermarked_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    watermarked_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("\x27pending\x27")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    signed_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    distributed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
