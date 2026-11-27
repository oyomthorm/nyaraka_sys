from uuid import UUID

from sqlalchemy import UUID as SAUUID
from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nyaraka.models.base import Base, TimestampMixin, UUIDMixin


class Evidence(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "evidence"

    storage_uri: Mapped[str] = mapped_column(Text, nullable=False)
    submitted_by: Mapped[UUID | None] = mapped_column(
        SAUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    matched_distribution_id: Mapped[UUID | None] = mapped_column(
        SAUUID(as_uuid=True),
        ForeignKey("distributions.id", ondelete="SET NULL"),
        nullable=True,
    )
    confidence: Mapped[str | None] = mapped_column(String(16), nullable=True)
    report: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
