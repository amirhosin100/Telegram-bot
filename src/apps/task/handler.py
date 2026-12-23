"""Command and conversation handlers for the task manager."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from apps.account.models import User
from apps.task import services
from apps.task.enums import Action
from apps.task.keyboards import TaskCallback, date_keyboard, task_button
from apps.task.models import Task
from apps.task.states import AddTask, EditTask
from apps.task.views import (
    ask_description,
    show_list,
    show_menu,
    show_task,
    show_task_missing,
)
from config import settings
from core.formatting import FormattedText
from utils.dates import format_date, parse_date, today
from utils.telegram import render_message, warn_user
from utils.text import escape_html, normalize_whitespace

MAX_TITLE_LENGTH = 255
_TIMEZONE = ZoneInfo(settings.TIMEZONE)
_BAD_DATE = (
    "I couldn't read that date. Please use the format YYYY-MM-DD, e.g. 2026-12-31."
)

router = Router(name="task")
_in_flow = StateFilter(
    AddTask.title,
    AddTask.date,
    AddTask.description,
    EditTask.title,
    EditTask.date,
    EditTask.description,
)


def shortcut_date(value):
    return today(_TIMEZONE) + dt.timedelta(days=1 if value == "tomorrow" else 0)


@router.message(Command("tasks"))
async def cmd_tasks(message, state: FSMContext, user: User):
    await state.clear()

    await show_menu(message, user)


@router.message(Command("cancel"), _in_flow)
async def cmd_cancel(message, state: FSMContext, user: User):
    await state.clear()

    await show_menu(message, user, "🙌 Cancelled — nothing was changed.")


@router.callback_query(TaskCallback.filter(F.action == Action.NOOP))
async def cb_noop(callback):
    await callback.answer()


@router.callback_query(TaskCallback.filter(F.action == Action.MENU))
async def cb_menu(callback, state: FSMContext, user: User):
    await state.clear()

    await show_menu(callback, user)


@router.callback_query(TaskCallback.filter(F.action == Action.LIST))
async def cb_list(callback, callback_data: TaskCallback, state: FSMContext, user: User):
    await state.clear()

    await show_list(callback, user, callback_data.page)


@router.callback_query(TaskCallback.filter(F.action == Action.VIEW))
async def cb_view(callback, callback_data: TaskCallback, state: FSMContext, user: User):
    await state.clear()

    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        await show_task_missing(callback, callback_data.page)
        return

    await show_task(callback, task, callback_data.page)


@router.callback_query(TaskCallback.filter(F.action == Action.TOGGLE))
async def cb_toggle(callback, callback_data: TaskCallback, user: User):
    task = await services.toggle_task(user.id, callback_data.task_id)
    if task is None:
        await show_task_missing(callback, callback_data.page)
        return

    toast = (
        "🎉 Awesome, task completed!" if task.is_done else "↩️ Moved back to in progress"
    )
    await show_task(callback, task, callback_data.page, toast=toast)


@router.callback_query(TaskCallback.filter(F.action == Action.ASK_DELETE))
async def cb_ask_delete(callback, callback_data: TaskCallback, user: User):
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        await show_task_missing(callback, callback_data.page)
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                task_button("🗑 Yes, delete", Action.DELETE, task.id, callback_data.page),
                task_button("↩️ Keep it", Action.VIEW, task.id, callback_data.page),
            ]
        ]
    )
    await render_message(
        callback,
        f"🗑 <b>Delete this task?</b>\n\n“{escape_html(task.title)}”\n\n"
        "<i>This can't be undone.</i>",
        keyboard,
    )


@router.callback_query(TaskCallback.filter(F.action == Action.DELETE))
async def cb_delete(callback, callback_data: TaskCallback, user: User):
    deleted = await services.delete_task(user.id, callback_data.task_id)
    notice = (
        "🗑 <b>Task deleted.</b> Fresh start!"
        if deleted
        else "🔍 That task was already gone."
    )
    await show_list(callback, user, callback_data.page, notice)


@router.callback_query(TaskCallback.filter(F.action == Action.ADD))
async def cb_add(callback, state: FSMContext):
    await state.clear()
    await state.set_state(AddTask.title)

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[task_button("❌ Cancel", Action.MENU)]]
    )
    await render_message(
        callback,
        "✨ <b>New task</b>\n\nWhat do you need to get done?\n"
        "Send me a short, catchy <b>title</b>.",
        keyboard,
    )


async def finish_add(
    target: Message | CallbackQuery,
    state: FSMContext,
    user: User,
    description: FormattedText | None,
):
    data = await state.get_data()
    await state.clear()

    task = await services.create_task(
        user.id, data["title"], dt.date.fromisoformat(data["date"]), description
    )
    await show_task(target, task, 0, "🎉 <b>Task created!</b> You've got this 💪")


@router.message(AddTask.title, F.text, ~F.text.startswith("/"))
async def add_title(message, state: FSMContext):
    title = normalize_whitespace(message.text)
    if len(title) > MAX_TITLE_LENGTH:
        await warn_user(
            message, f"That title is too long (max {MAX_TITLE_LENGTH} characters)."
        )
        return

    await state.update_data(title=title)
    await state.set_state(AddTask.date)

    await render_message(
        message,
        "📅 <b>When is it for?</b>\n\nPick the day for this task — "
        "tap a shortcut or type a date "
        "like <code>2026-12-31</code>.",
        date_keyboard(task_button("❌ Cancel", Action.MENU)),
    )


async def after_add_date(target: Message | CallbackQuery, state: FSMContext, day: dt.date):
    # ISO text keeps FSM data JSON-safe.
    await state.update_data(date=day.isoformat())
    await state.set_state(AddTask.description)

    await ask_description(target)


@router.message(AddTask.date, F.text, ~F.text.startswith("/"))
async def add_date(message, state: FSMContext):
    day = parse_date(message.text)
    if day is None:
        await warn_user(message, _BAD_DATE)
        return

    await after_add_date(message, state, day)


@router.callback_query(TaskCallback.filter(F.action == Action.PICK_DATE), AddTask.date)
async def add_pick_date(callback, callback_data: TaskCallback, state: FSMContext):
    await after_add_date(callback, state, shortcut_date(callback_data.value))


@router.message(AddTask.description, F.text, ~F.text.startswith("/"))
async def add_description(message, state: FSMContext, user: User):
    await finish_add(message, state, user, FormattedText.from_message(message))


@router.callback_query(TaskCallback.filter(F.action == Action.SKIP), AddTask.description)
async def add_skip_description(callback, state: FSMContext, user: User):
    await finish_add(callback, state, user, None)


async def start_edit(state: FSMContext, next_state: State, task: Task, page):
    await state.clear()
    await state.set_state(next_state)
    await state.update_data(task_id=task.id, page=page)


async def save_edit(
    target: Message | CallbackQuery,
    state: FSMContext,
    user: User,
    notice,
    **values: str | dt.date | FormattedText | None,
):
    data = await state.get_data()
    await state.clear()

    task = await services.update_task(user.id, data["task_id"], **values)
    if task is None:
        await show_task_missing(target, data["page"])
        return

    await show_task(target, task, data["page"], notice)


@router.callback_query(TaskCallback.filter(F.action == Action.EDIT))
async def cb_edit(callback, callback_data: TaskCallback, state: FSMContext, user: User):
    await state.clear()

    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        await show_task_missing(callback, callback_data.page)
        return

    page = callback_data.page
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [task_button("🏷 Title", Action.EDIT_TITLE, task.id, page)],
            [task_button("📅 Date", Action.EDIT_DATE, task.id, page)],
            [task_button("📄 Description", Action.EDIT_DESC, task.id, page)],
            [task_button("⬅️ Back", Action.VIEW, task.id, page)],
        ]
    )
    await render_message(
        callback, "✏️ <b>Edit task</b>\n\nWhat would you like to change?", keyboard
    )


@router.callback_query(TaskCallback.filter(F.action == Action.EDIT_TITLE))
async def cb_edit_title(
    callback, callback_data: TaskCallback, state: FSMContext, user: User
):
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        await show_task_missing(callback, callback_data.page)
        return

    await start_edit(state, EditTask.title, task, callback_data.page)

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [task_button("❌ Cancel", Action.VIEW, task.id, callback_data.page)]
        ]
    )
    await render_message(
        callback,
        f"🏷 <b>New title</b>\n\nCurrent: <i>{escape_html(task.title)}</i>\n\n"
        "Send me the new title.",
        keyboard,
    )


@router.callback_query(TaskCallback.filter(F.action == Action.EDIT_DATE))
async def cb_edit_date(
    callback, callback_data: TaskCallback, state: FSMContext, user: User
):
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        await show_task_missing(callback, callback_data.page)
        return

    await start_edit(state, EditTask.date, task, callback_data.page)

    current_date = format_date(task.date, reference=today(_TIMEZONE))
    await render_message(
        callback,
        f"📅 <b>New date</b>\n\nCurrent: <i>{current_date}</i>\n\n"
        "Tap a shortcut or type a date like <code>2026-12-31</code>.",
        date_keyboard(task_button("❌ Cancel", Action.VIEW, task.id, callback_data.page)),
    )


@router.callback_query(TaskCallback.filter(F.action == Action.EDIT_DESC))
async def cb_edit_desc(
    callback, callback_data: TaskCallback, state: FSMContext, user: User
):
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        await show_task_missing(callback, callback_data.page)
        return

    await start_edit(state, EditTask.description, task, callback_data.page)

    rows = []
    if task.description is not None:
        rows.append(
            [
                task_button(
                    "🧹 Clear description", Action.CLEAR_DESC, task.id, callback_data.page
                )
            ]
        )
    rows.append([task_button("❌ Cancel", Action.VIEW, task.id, callback_data.page)])
    await render_message(
        callback,
        "📄 <b>New description</b>\n\nSend me the new text — formatting is kept.",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.message(EditTask.title, F.text, ~F.text.startswith("/"))
async def edit_title(message, state: FSMContext, user: User):
    title = normalize_whitespace(message.text)
    if len(title) > MAX_TITLE_LENGTH:
        await warn_user(
            message, f"That title is too long (max {MAX_TITLE_LENGTH} characters)."
        )
        return

    await save_edit(message, state, user, "✅ <b>Title updated!</b>", title=title)


@router.message(EditTask.date, F.text, ~F.text.startswith("/"))
async def edit_date(message, state: FSMContext, user: User):
    day = parse_date(message.text)
    if day is None:
        await warn_user(message, _BAD_DATE)
        return

    await save_edit(message, state, user, "✅ <b>Date updated!</b>", date=day)


@router.callback_query(TaskCallback.filter(F.action == Action.PICK_DATE), EditTask.date)
async def edit_pick_date(
    callback, callback_data: TaskCallback, state: FSMContext, user: User
):
    await save_edit(
        callback,
        state,
        user,
        "✅ <b>Date updated!</b>",
        date=shortcut_date(callback_data.value),
    )


@router.message(EditTask.description, F.text, ~F.text.startswith("/"))
async def edit_description(message, state: FSMContext, user: User):
    await save_edit(
        message,
        state,
        user,
        "✅ <b>Description updated!</b>",
        description=FormattedText.from_message(message),
    )


@router.callback_query(TaskCallback.filter(F.action == Action.CLEAR_DESC))
async def cb_clear_desc(
    callback, callback_data: TaskCallback, state: FSMContext, user: User
):
    await state.clear()

    task = await services.update_task(user.id, callback_data.task_id, description=None)
    if task is None:
        await show_task_missing(callback, callback_data.page)
        return

    await show_task(callback, task, callback_data.page, "🧹 <b>Description cleared.</b>")


@router.message(_in_flow, ~F.text)
async def not_text(message):
    await warn_user(message, "Please send a text message.")


@router.callback_query(TaskCallback.filter())
async def stale_button(callback):
    await callback.answer(
        "This button has expired. Send /tasks to start again.", show_alert=True
    )
