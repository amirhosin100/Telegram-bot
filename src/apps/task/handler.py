"""Task manager: ``/tasks`` opens an inline-button menu to browse, complete, edit,
delete and add tasks. Lists are paginated through ``core.pagination``."""

from __future__ import annotations

import datetime as dt
import html
from enum import StrEnum
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from apps.account.models import User
from apps.task import services
from apps.task.models import Task
from config import settings
from core.formatting import FormattedText
from core.pagination import DEFAULT_PAGE_SIZE, paginate, pagination_row

MAX_TITLE_LENGTH = 255
_MAX_TEXT = 4000  # Telegram's hard limit is 4096 characters
_DIVIDER = "━━━━━━━━━━━━━━"
_TZ = ZoneInfo(settings.TIMEZONE)
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")  # Persian / Arabic digits
_BAD_DATE = "I couldn't read that date. Please use the format YYYY-MM-DD, e.g. 2026-12-31."


# --------------------------------------------------------------------------- #
# callbacks & states
# --------------------------------------------------------------------------- #
class Action(StrEnum):
    MENU = "menu"
    LIST = "list"
    VIEW = "view"
    TOGGLE = "toggle"
    EDIT = "edit"
    EDIT_TITLE = "edit_title"
    EDIT_DATE = "edit_date"
    EDIT_DESC = "edit_desc"
    CLEAR_DESC = "clear_desc"
    ASK_DELETE = "ask_del"
    DELETE = "delete"
    ADD = "add"
    SKIP = "skip"
    PICK_DATE = "pick_date"
    NOOP = "noop"


class TaskCallback(CallbackData, prefix="task"):
    action: str
    task_id: int = 0
    page: int = 0
    value: str = ""


class AddTask(StatesGroup):
    title = State()
    date = State()
    description = State()


class EditTask(StatesGroup):
    title = State()
    date = State()
    description = State()


router = Router(name="task")
_in_flow = StateFilter(
    AddTask.title,
    AddTask.date,
    AddTask.description,
    EditTask.title,
    EditTask.date,
    EditTask.description,
)


# --------------------------------------------------------------------------- #
# ui helpers
# --------------------------------------------------------------------------- #
def _esc(value: object) -> str:
    return html.escape(str(value), quote=False)


def _data(action: Action, task_id: int = 0, page: int = 0, value: str = "") -> str:
    return TaskCallback(action=action, task_id=task_id, page=page, value=value).pack()


def _btn(
    text: str, action: Action, task_id: int = 0, page: int = 0, value: str = ""
) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=_data(action, task_id, page, value))


def _kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _today() -> dt.date:
    return dt.datetime.now(_TZ).date()


def _format_date(day: dt.date) -> str:
    text = day.strftime("%A, %b %d, %Y")
    label = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((day - _today()).days)
    return f"{text} · {label}" if label else text


def _parse_date(raw: str) -> dt.date | None:
    """Accepts 2026-12-31, 2026/12/31 or 2026.12.31 (also with Persian/Arabic digits)."""
    parts = raw.strip().translate(_DIGITS).replace("/", "-").replace(".", "-").split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts) or len(parts[0]) != 4:
        return None
    try:
        return dt.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def _shortcut_date(value: str) -> dt.date:
    return _today() + dt.timedelta(days=1 if value == "tomorrow" else 0)


def _date_keyboard(cancel: InlineKeyboardButton) -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("📅 Today", Action.PICK_DATE, value="today"),
                _btn("🌅 Tomorrow", Action.PICK_DATE, value="tomorrow"),
            ],
            [cancel],
        ]
    )


def _list_label(task: Task) -> str:
    icon = "✅" if task.is_done else "⬜️"
    title = " ".join(task.title.split())
    if len(title) > 40:
        title = title[:39] + "…"
    return f"{icon}  {title}"


def _task_text(task: Task) -> str:
    def build(description_html: str) -> str:
        status = "✅ <b>Completed</b>" if task.is_done else "⏳ <b>In progress</b>"
        return (
            f"📝 <b>{_esc(task.title)}</b>\n\n"
            f"{description_html}\n\n"
            f"{_DIVIDER}\n"
            f"📅 <b>{_format_date(task.date)}</b>\n"
            f"{status}"
        )

    desc = task.description
    if desc is None or not desc.text.strip():
        return build("<i>No description provided.</i>")

    text = build(desc.to_html())
    if len(text) > _MAX_TEXT:  # formatted text too long for one message: show plain, trimmed
        text = build(_esc(desc.text[:2500]) + "…")
    return text


async def _render(
    target: Message | CallbackQuery,
    text: str,
    markup: InlineKeyboardMarkup | None = None,
    *,
    toast: str | None = None,
) -> None:
    """Answer a message, or edit the message a button was pressed on."""
    if isinstance(target, CallbackQuery):
        await target.answer(toast)
        if isinstance(target.message, Message):
            try:
                await target.message.edit_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
            except TelegramBadRequest as exc:
                if "message is not modified" not in str(exc):
                    raise
        else:  # message too old to edit
            await target.bot.send_message(
                target.from_user.id, text, reply_markup=markup, parse_mode=ParseMode.HTML
            )
    else:
        await target.answer(text, reply_markup=markup, parse_mode=ParseMode.HTML)


async def _warn(target: Message | CallbackQuery, text: str) -> None:
    if isinstance(target, CallbackQuery):
        await target.answer(text, show_alert=True)
    else:
        await target.answer(f"⚠️ {text}\nTry again, or send /cancel to stop.")


# --------------------------------------------------------------------------- #
# screens
# --------------------------------------------------------------------------- #
async def _show_menu(target: Message | CallbackQuery, user: User, notice: str = "") -> None:
    pending, done = await services.task_stats(user.id)
    if pending + done == 0:
        summary = "Your list is empty — the perfect moment to start something great ✨"
    else:
        summary = f"⏳ Pending: <b>{pending}</b>    ✅ Done: <b>{done}</b>"

    text = f"🗂 <b>Task Manager</b>\n\n{summary}\n\nWhat would you like to do?"
    kb = _kb(
        [
            [_btn("📋 My Tasks", Action.LIST)],
            [_btn("➕ Add Task", Action.ADD)],
        ]
    )
    await _render(target, f"{notice}\n\n{text}".strip(), kb)


async def _show_list(target: Message | CallbackQuery, user: User, page_number: int, notice: str = "") -> None:
    page = await paginate(
        lambda offset, limit: services.list_tasks(user.id, offset, limit),
        page=page_number,
        size=DEFAULT_PAGE_SIZE,
    )

    if page.is_empty:
        text = (
            "📭 <b>No tasks yet</b>\n\n"
            "Your to-do list is squeaky clean. Add your first task and get things moving! 🚀"
        )
        kb = _kb([[_btn("➕ Add Task", Action.ADD)], [_btn("⬅️ Menu", Action.MENU)]])
        await _render(target, f"{notice}\n\n{text}".strip(), kb)
        return

    rows = [[_btn(_list_label(task), Action.VIEW, task.id, page.number)] for task in page.items]
    nav = pagination_row(
        page,
        callback_for=lambda n: _data(Action.LIST, page=n),
        noop_callback=_data(Action.NOOP),
    )
    if nav:
        rows.append(nav)
    rows.append([_btn("➕ Add Task", Action.ADD), _btn("⬅️ Menu", Action.MENU)])

    text = (
        "📋 <b>Your Tasks</b>\n"
        f"<i>{page.total} in total · page {page.number + 1} of {page.pages}</i>\n\n"
        "Tap a task to open it 👇"
    )
    await _render(target, f"{notice}\n\n{text}".strip(), _kb(rows))


async def _show_task(
    target: Message | CallbackQuery,
    task: Task,
    page: int,
    notice: str = "",
    toast: str | None = None,
) -> None:
    if task.is_done:
        done_btn = _btn("✅ Done  ·  tap to undo", Action.TOGGLE, task.id, page)
    else:
        done_btn = _btn("☑️ Mark as done", Action.TOGGLE, task.id, page)

    kb = _kb(
        [
            [done_btn],
            [
                _btn("🗑 Delete", Action.ASK_DELETE, task.id, page),
                _btn("✏️ Edit", Action.EDIT, task.id, page),
            ],
            [_btn("⬅️ Back to list", Action.LIST, page=page)],
        ]
    )
    await _render(target, f"{notice}\n\n{_task_text(task)}".strip(), kb, toast=toast)


async def _task_missing(target: Message | CallbackQuery, page: int = 0) -> None:
    kb = _kb([[_btn("⬅️ Back to list", Action.LIST, page=page)]])
    await _render(target, "🔍 <b>Task not found</b>\nIt may have been deleted already.", kb)


async def _open_task(target: Message | CallbackQuery, user: User, task_id: int, page: int, notice: str = "") -> None:
    task = await services.get_task(user.id, task_id)
    if task is None:
        await _task_missing(target, page)
    else:
        await _show_task(target, task, page, notice)


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #
@router.message(Command("tasks"))
async def cmd_tasks(message: Message, state: FSMContext, user: User) -> None:
    await state.clear()
    await _show_menu(message, user)


@router.message(Command("cancel"), _in_flow)
async def cmd_cancel(message: Message, state: FSMContext, user: User) -> None:
    await state.clear()
    await _show_menu(message, user, "🙌 Cancelled — nothing was changed.")


# --------------------------------------------------------------------------- #
# navigation callbacks (all of them leave any running flow)
# --------------------------------------------------------------------------- #
@router.callback_query(TaskCallback.filter(F.action == Action.NOOP))
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(TaskCallback.filter(F.action == Action.MENU))
async def cb_menu(callback: CallbackQuery, state: FSMContext, user: User) -> None:
    await state.clear()
    await _show_menu(callback, user)


@router.callback_query(TaskCallback.filter(F.action == Action.LIST))
async def cb_list(callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext, user: User) -> None:
    await state.clear()
    await _show_list(callback, user, callback_data.page)


@router.callback_query(TaskCallback.filter(F.action == Action.VIEW))
async def cb_view(callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext, user: User) -> None:
    await state.clear()
    await _open_task(callback, user, callback_data.task_id, callback_data.page)


# --------------------------------------------------------------------------- #
# done / undo
# --------------------------------------------------------------------------- #
@router.callback_query(TaskCallback.filter(F.action == Action.TOGGLE))
async def cb_toggle(callback: CallbackQuery, callback_data: TaskCallback, user: User) -> None:
    task = await services.toggle_task(user.id, callback_data.task_id)
    if task is None:
        return await _task_missing(callback, callback_data.page)
    toast = "🎉 Awesome, task completed!" if task.is_done else "↩️ Moved back to in progress"
    await _show_task(callback, task, callback_data.page, toast=toast)


# --------------------------------------------------------------------------- #
# delete
# --------------------------------------------------------------------------- #
@router.callback_query(TaskCallback.filter(F.action == Action.ASK_DELETE))
async def cb_ask_delete(callback: CallbackQuery, callback_data: TaskCallback, user: User) -> None:
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        return await _task_missing(callback, callback_data.page)

    kb = _kb(
        [
            [
                _btn("🗑 Yes, delete", Action.DELETE, task.id, callback_data.page),
                _btn("↩️ Keep it", Action.VIEW, task.id, callback_data.page),
            ]
        ]
    )
    await _render(
        callback,
        f"🗑 <b>Delete this task?</b>\n\n“{_esc(task.title)}”\n\n<i>This can't be undone.</i>",
        kb,
    )


@router.callback_query(TaskCallback.filter(F.action == Action.DELETE))
async def cb_delete(callback: CallbackQuery, callback_data: TaskCallback, user: User) -> None:
    deleted = await services.delete_task(user.id, callback_data.task_id)
    notice = "🗑 <b>Task deleted.</b> Fresh start!" if deleted else "🔍 That task was already gone."
    await _show_list(callback, user, callback_data.page, notice)


# --------------------------------------------------------------------------- #
# add flow
# --------------------------------------------------------------------------- #
@router.callback_query(TaskCallback.filter(F.action == Action.ADD))
async def cb_add(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(AddTask.title)
    kb = _kb([[_btn("❌ Cancel", Action.MENU)]])
    await _render(
        callback,
        "✨ <b>New task</b>\n\nWhat do you need to get done?\nSend me a short, catchy <b>title</b>.",
        kb,
    )


async def _ask_description(target: Message | CallbackQuery) -> None:
    kb = _kb([[_btn("⏭ Skip", Action.SKIP)], [_btn("❌ Cancel", Action.MENU)]])
    await _render(
        target,
        "📝 <b>Almost there!</b>\n\nNow add a <b>description</b> — details, links, notes… "
        "anything that helps future-you.\n<i>Your formatting (bold, links, …) is kept.</i>",
        kb,
    )


async def _finish_add(
    target: Message | CallbackQuery, state: FSMContext, user: User, description: FormattedText | None
) -> None:
    data = await state.get_data()
    await state.clear()
    task = await services.create_task(user.id, data["title"], dt.date.fromisoformat(data["date"]), description)
    await _show_task(target, task, 0, "🎉 <b>Task created!</b> You've got this 💪")


@router.message(AddTask.title, F.text, ~F.text.startswith("/"))
async def add_title(message: Message, state: FSMContext) -> None:
    title = " ".join(message.text.split())
    if len(title) > MAX_TITLE_LENGTH:
        return await _warn(message, f"That title is too long (max {MAX_TITLE_LENGTH} characters).")

    await state.update_data(title=title)
    await state.set_state(AddTask.date)
    await _render(
        message,
        "📅 <b>When is it for?</b>\n\nPick the day for this task — tap a shortcut or type a date "
        "like <code>2026-12-31</code>.",
        _date_keyboard(_btn("❌ Cancel", Action.MENU)),
    )


async def _after_add_date(target: Message | CallbackQuery, state: FSMContext, day: dt.date) -> None:
    await state.update_data(date=day.isoformat())  # ISO text keeps FSM data JSON-safe
    await state.set_state(AddTask.description)
    await _ask_description(target)


@router.message(AddTask.date, F.text, ~F.text.startswith("/"))
async def add_date(message: Message, state: FSMContext) -> None:
    day = _parse_date(message.text)
    if day is None:
        return await _warn(message, _BAD_DATE)
    await _after_add_date(message, state, day)


@router.callback_query(TaskCallback.filter(F.action == Action.PICK_DATE), AddTask.date)
async def add_pick_date(callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext) -> None:
    await _after_add_date(callback, state, _shortcut_date(callback_data.value))


@router.message(AddTask.description, F.text, ~F.text.startswith("/"))
async def add_description(message: Message, state: FSMContext, user: User) -> None:
    await _finish_add(message, state, user, FormattedText.from_message(message))


@router.callback_query(TaskCallback.filter(F.action == Action.SKIP), AddTask.description)
async def add_skip_description(callback: CallbackQuery, state: FSMContext, user: User) -> None:
    await _finish_add(callback, state, user, None)


# --------------------------------------------------------------------------- #
# edit flow
# --------------------------------------------------------------------------- #
@router.callback_query(TaskCallback.filter(F.action == Action.EDIT))
async def cb_edit(callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext, user: User) -> None:
    await state.clear()
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        return await _task_missing(callback, callback_data.page)

    page = callback_data.page
    kb = _kb(
        [
            [_btn("🏷 Title", Action.EDIT_TITLE, task.id, page)],
            [_btn("📅 Date", Action.EDIT_DATE, task.id, page)],
            [_btn("📄 Description", Action.EDIT_DESC, task.id, page)],
            [_btn("⬅️ Back", Action.VIEW, task.id, page)],
        ]
    )
    await _render(callback, "✏️ <b>Edit task</b>\n\nWhat would you like to change?", kb)


@router.callback_query(TaskCallback.filter(F.action == Action.EDIT_TITLE))
async def cb_edit_title(
    callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext, user: User
) -> None:
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        return await _task_missing(callback, callback_data.page)

    await state.clear()
    await state.set_state(EditTask.title)
    await state.update_data(task_id=task.id, page=callback_data.page)
    kb = _kb([[_btn("❌ Cancel", Action.VIEW, task.id, callback_data.page)]])
    await _render(
        callback,
        f"🏷 <b>New title</b>\n\nCurrent: <i>{_esc(task.title)}</i>\n\nSend me the new title.",
        kb,
    )


@router.callback_query(TaskCallback.filter(F.action == Action.EDIT_DATE))
async def cb_edit_date(
    callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext, user: User
) -> None:
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        return await _task_missing(callback, callback_data.page)

    await state.clear()
    await state.set_state(EditTask.date)
    await state.update_data(task_id=task.id, page=callback_data.page)
    await _render(
        callback,
        f"📅 <b>New date</b>\n\nCurrent: <i>{_format_date(task.date)}</i>\n\n"
        "Tap a shortcut or type a date like <code>2026-12-31</code>.",
        _date_keyboard(_btn("❌ Cancel", Action.VIEW, task.id, callback_data.page)),
    )


@router.callback_query(TaskCallback.filter(F.action == Action.EDIT_DESC))
async def cb_edit_desc(
    callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext, user: User
) -> None:
    task = await services.get_task(user.id, callback_data.task_id)
    if task is None:
        return await _task_missing(callback, callback_data.page)

    await state.clear()
    await state.set_state(EditTask.description)
    await state.update_data(task_id=task.id, page=callback_data.page)

    rows = []
    if task.description is not None:
        rows.append([_btn("🧹 Clear description", Action.CLEAR_DESC, task.id, callback_data.page)])
    rows.append([_btn("❌ Cancel", Action.VIEW, task.id, callback_data.page)])
    await _render(
        callback,
        "📄 <b>New description</b>\n\nSend me the new text — formatting is kept.",
        _kb(rows),
    )


@router.message(EditTask.title, F.text, ~F.text.startswith("/"))
async def edit_title(message: Message, state: FSMContext, user: User) -> None:
    title = " ".join(message.text.split())
    if len(title) > MAX_TITLE_LENGTH:
        return await _warn(message, f"That title is too long (max {MAX_TITLE_LENGTH} characters).")

    data = await state.get_data()
    await state.clear()
    task = await services.update_task(user.id, data["task_id"], title=title)
    if task is None:
        return await _task_missing(message, data["page"])
    await _show_task(message, task, data["page"], "✅ <b>Title updated!</b>")


async def _save_date(target: Message | CallbackQuery, state: FSMContext, user: User, day: dt.date) -> None:
    data = await state.get_data()
    await state.clear()
    task = await services.update_task(user.id, data["task_id"], date=day)
    if task is None:
        return await _task_missing(target, data["page"])
    await _show_task(target, task, data["page"], "✅ <b>Date updated!</b>")


@router.message(EditTask.date, F.text, ~F.text.startswith("/"))
async def edit_date(message: Message, state: FSMContext, user: User) -> None:
    day = _parse_date(message.text)
    if day is None:
        return await _warn(message, _BAD_DATE)
    await _save_date(message, state, user, day)


@router.callback_query(TaskCallback.filter(F.action == Action.PICK_DATE), EditTask.date)
async def edit_pick_date(
    callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext, user: User
) -> None:
    await _save_date(callback, state, user, _shortcut_date(callback_data.value))


@router.message(EditTask.description, F.text, ~F.text.startswith("/"))
async def edit_description(message: Message, state: FSMContext, user: User) -> None:
    data = await state.get_data()
    await state.clear()
    task = await services.update_task(
        user.id, data["task_id"], description=FormattedText.from_message(message)
    )
    if task is None:
        return await _task_missing(message, data["page"])
    await _show_task(message, task, data["page"], "✅ <b>Description updated!</b>")


@router.callback_query(TaskCallback.filter(F.action == Action.CLEAR_DESC))
async def cb_clear_desc(
    callback: CallbackQuery, callback_data: TaskCallback, state: FSMContext, user: User
) -> None:
    await state.clear()
    task = await services.update_task(user.id, callback_data.task_id, description=None)
    if task is None:
        return await _task_missing(callback, callback_data.page)
    await _show_task(callback, task, callback_data.page, "🧹 <b>Description cleared.</b>")


# --------------------------------------------------------------------------- #
# fallbacks
# --------------------------------------------------------------------------- #
@router.message(_in_flow, ~F.text)
async def not_text(message: Message) -> None:
    await _warn(message, "Please send a text message.")


@router.callback_query(TaskCallback.filter())
async def stale_button(callback: CallbackQuery) -> None:
    await callback.answer("This button has expired. Send /tasks to start again.", show_alert=True)
