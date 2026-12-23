"""Shared helpers for Telegram events and messages."""

from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, TelegramObject
from aiogram.types import User as TgUser


def resolve_telegram_user(event: TelegramObject, data) -> TgUser | None:
    return data.get("event_from_user") or getattr(event, "from_user", None)


async def render_message(
    target: Message | CallbackQuery,
    text,
    markup: InlineKeyboardMarkup | None = None,
    *,
    toast: str | None = None,
):
    """Answer a message, or edit the message a button was pressed on."""
    if isinstance(target, CallbackQuery):
        await target.answer(toast)
        if isinstance(target.message, Message):
            try:
                await target.message.edit_text(
                    text, reply_markup=markup, parse_mode=ParseMode.HTML
                )
            except TelegramBadRequest as exc:
                if "message is not modified" not in str(exc):
                    raise
        else:
            await target.bot.send_message(
                target.from_user.id, text, reply_markup=markup, parse_mode=ParseMode.HTML
            )
    else:
        await target.answer(text, reply_markup=markup, parse_mode=ParseMode.HTML)


async def warn_user(target: Message | CallbackQuery, text):
    if isinstance(target, CallbackQuery):
        await target.answer(text, show_alert=True)
    else:
        await target.answer(f"⚠️ {text}\nTry again, or send /cancel to stop.")
