from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from nyaraka.models.base import Base, TimestampMixin, UUIDMixin


class Recipient(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "recipients"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
