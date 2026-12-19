"""Reusable Telegram formatted text abstraction backed by PostgreSQL JSONB."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Self

from aiogram import Bot
from aiogram.types import Message, MessageEntity
from aiogram.utils.text_decorations import html_decoration
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator


class AbstractFormattedText(ABC):
    """Abstract contract for Telegram formatted text persisted in a database."""

    text: str
    entities: list[MessageEntity]

    @classmethod
    @abstractmethod
    def from_message(cls, message: Message) -> Self:
        """Build an instance from an incoming Telegram message."""

    @classmethod
    @abstractmethod
    def from_db(cls, value: dict[str, Any] | None) -> Self | None:
        """Reload an instance from its stored database representation."""

    @abstractmethod
    def to_db(self) -> dict[str, Any]:
        """Serialize the formatted text for database storage."""

    @abstractmethod
    def to_html(self) -> str:
        """Render the text and entities as a Telegram HTML string."""

    @abstractmethod
    def to_telegram_kwargs(self) -> dict[str, Any]:
        """Return keyword arguments for sending this message via aiogram."""

    @abstractmethod
    async def send(
        self,
        target: Message | Bot,
        chat_id: int | None = None,
        **kwargs: Any,
    ) -> Message:
        """Send the formatted message to Telegram."""


@dataclass(slots=True)
class FormattedText(AbstractFormattedText):
    """Telegram formatted text storing plain text alongside ``MessageEntity`` objects."""

    text: str = ""
    entities: list[MessageEntity] = field(default_factory=list)

    @classmethod
    def from_message(cls, message: Message) -> Self:
        """Extract text (or caption) and its formatting entities from ``message``."""
        if message.text is not None:
            return cls(
                text=message.text,
                entities=list(message.entities or ()),
            )
        if message.caption is not None:
            return cls(
                text=message.caption,
                entities=list(message.caption_entities or ()),
            )
        raise ValueError("Message has neither text nor caption.")

    @classmethod
    def from_db(cls, value: dict[str, Any] | None) -> Self | None:
        """Reload ``FormattedText`` from a JSONB dict stored in PostgreSQL."""
        if value is None:
            return None
        raw_entities = value.get("entities") or ()
        return cls(
            text=str(value.get("text", "")),
            entities=[MessageEntity.model_validate(item) for item in raw_entities],
        )

    def to_db(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict for PostgreSQL ``JSONB`` storage."""
        return {
            "text": self.text,
            "entities": [
                entity.model_dump(mode="json", exclude_none=True)
                for entity in self.entities
            ],
        }

    def to_html(self) -> str:
        """Render as Telegram-safe HTML using ``html_decoration``."""
        return html_decoration.unparse(self.text, self.entities)

    def to_telegram_kwargs(self) -> dict[str, Any]:
        """Return kwargs for ``Message.answer`` / ``Bot.send_message``."""
        return {
            "text": self.text,
            "entities": self.entities,
            "parse_mode": None,
        }

    async def send(
        self,
        target: Message | Bot,
        chat_id: int | None = None,
        **kwargs: Any,
    ) -> Message:
        """Send this formatted text via a ``Message`` (reply/answer) or ``Bot``."""
        payload = {**self.to_telegram_kwargs(), **kwargs}
        if isinstance(target, Message):
            return await target.answer(**payload)
        if chat_id is None:
            raise ValueError("chat_id is required when sending via Bot.")
        return await target.send_message(chat_id=chat_id, **payload)


class FormattedTextType(TypeDecorator[FormattedText]):
    """SQLAlchemy column type that stores ``FormattedText`` in PostgreSQL ``JSONB``."""

    impl = JSONB
    cache_ok = True

    def process_bind_param(
        self,
        value: AbstractFormattedText | dict[str, Any] | str | None,
        dialect: Dialect,
    ) -> dict[str, Any] | None:
        if value is None:
            return None
        if isinstance(value, AbstractFormattedText):
            return value.to_db()
        if isinstance(value, str):
            return FormattedText(text=value).to_db()
        if isinstance(value, dict):
            parsed = FormattedText.from_db(value)
            return parsed.to_db() if parsed is not None else None
        raise TypeError(f"Unsupported value for FormattedTextType: {type(value)!r}")

    def process_result_value(
        self,
        value: dict[str, Any] | None,
        dialect: Dialect,
    ) -> FormattedText | None:
        return FormattedText.from_db(value)
