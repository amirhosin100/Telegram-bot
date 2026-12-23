"""Task-specific inline buttons and date shortcuts."""

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from apps.task.enums import Action


class TaskCallback(CallbackData, prefix="task"):
    action: str
    task_id: int = 0
    page: int = 0
    value: str = ""


def task_callback_data(action: Action, task_id=0, page=0, value=""):
    return TaskCallback(action=action, task_id=task_id, page=page, value=value).pack()


def task_button(text, action: Action, task_id=0, page=0, value=""):
    return InlineKeyboardButton(
        text=text, callback_data=task_callback_data(action, task_id, page, value)
    )


def date_keyboard(cancel: InlineKeyboardButton):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                task_button("📅 Today", Action.PICK_DATE, value="today"),
                task_button("🌅 Tomorrow", Action.PICK_DATE, value="tomorrow"),
            ],
            [cancel],
        ]
    )
