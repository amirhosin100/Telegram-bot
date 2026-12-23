from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from apps.account import services
from apps.account.models import User
from utils.telegram import resolve_telegram_user


class UserMiddleware(BaseMiddleware):
    """Load the DB user by ``telegram_id``, creating one if it does not exist."""

    async def __call__(self, handler, event: TelegramObject, data):
        tg_user = resolve_telegram_user(event, data)
        if tg_user is not None:
            user = await services.get_or_create_user(tg_user)
            data["user"] = await services.promote_if_configured_admin(user)

        return await handler(event, data)


class UserAdminMiddleware(BaseMiddleware):
    """Block non-admin users and notify them when access is denied."""

    def __init__(self, denied_message="⛔ You are not authorized to use this."):
        self.denied_message = denied_message

    async def __call__(self, handler, event: TelegramObject, data):
        user: User | None = data.get("user")
        if user is None:
            tg_user = resolve_telegram_user(event, data)
            if tg_user is not None:
                user = await services.get_user_by_telegram_id(tg_user.id)

        if user is None or not user.is_admin:
            if isinstance(event, CallbackQuery):
                await event.answer(self.denied_message, show_alert=True)
            elif isinstance(event, Message):
                await event.answer(self.denied_message)
            return None

        return await handler(event, data)
