from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.formatting import FormattedText, FormattedTextType
from database.base import Base
from database.mixins import TimestampMixin

if TYPE_CHECKING:
    from apps.account.models import User


class Task(TimestampMixin, Base):
    """A user task with an optional Telegram-formatted description."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[FormattedText | None] = mapped_column(
        FormattedTextType,
        nullable=True,
    )
    is_done: Mapped[bool] = mapped_column(default=False, server_default=false())
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()
