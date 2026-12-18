from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from aiogram.types import User as TgUser
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from apps.account.models import User
from config import settings
from database.session import session_scope
from utils.admin import is_admin_id


def _resolve_tg_user(event: TelegramObject, data: dict[str, Any]) -> TgUser | None:
    return data.get("event_from_user") or getattr(event, "from_user", None)


async def _get_user_by_telegram_id(telegram_id: int) -> User | None:
    async with session_scope() as session:
        return await session.scalar(select(User).where(User.telegram_id == telegram_id))


async def _get_or_create_user(tg_user: TgUser) -> User:
    user = await _get_user_by_telegram_id(tg_user.id)
    if user is not None:
        return user

    try:
        async with session_scope() as session:
            user = User(
                telegram_id=tg_user.id,
                username=(tg_user.username or "")[:32],
                is_admin=False,
                first_name=tg_user.first_name[:64] if tg_user.first_name else None,
                last_name=tg_user.last_name[:64] if tg_user.last_name else None,
            )
            session.add(user)
            await session.flush()
            await session.refresh(user)
            return user
    except IntegrityError:
        user = await _get_user_by_telegram_id(tg_user.id)
        if user is None:
            raise
        return user


async def _promote_if_configured_admin(user: User) -> User:
    """Make ``user`` an admin in the DB when their ID is listed in ADMIN_IDS."""
    if user.is_admin or not is_admin_id(user.telegram_id, settings.ADMIN_IDS):
        return user

    async with session_scope() as session:
        db_user = await session.get(User, user.id)
        if db_user is None:
            return user
        db_user.is_admin = True
        return db_user


class UserMiddleware(BaseMiddleware):
    """Load the DB user by ``telegram_id``, creating one if it does not exist."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = _resolve_tg_user(event, data)
        if tg_user is not None:
            user = await _get_or_create_user(tg_user)
            data["user"] = await _promote_if_configured_admin(user)
        return await handler(event, data)


class UserAdminMiddleware(BaseMiddleware):
    """Block non-admin users and notify them when access is denied."""

    def __init__(self, denied_message: str = "⛔ You are not authorized to use this.") -> None:
        self.denied_message = denied_message

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user: User | None = data.get("user")
        if user is None:
            tg_user = _resolve_tg_user(event, data)
            if tg_user is not None:
                user = await _get_user_by_telegram_id(tg_user.id)

        if user is None or not user.is_admin:
            if isinstance(event, CallbackQuery):
                await event.answer(self.denied_message, show_alert=True)
            elif isinstance(event, Message):
                await event.answer(self.denied_message)
            return None

        return await handler(event, data)
