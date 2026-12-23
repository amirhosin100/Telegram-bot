"""Task presentation and menu screens."""

from zoneinfo import ZoneInfo

from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from apps.account.models import User
from apps.task import services
from apps.task.enums import Action
from apps.task.keyboards import task_button, task_callback_data
from apps.task.models import Task
from config import settings
from core.pagination import DEFAULT_PAGE_SIZE, paginate, pagination_row
from utils.dates import format_date, today
from utils.telegram import render_message
from utils.text import escape_html, normalize_whitespace

_MAX_TEXT = 4000  # Telegram's hard limit is 4096 characters.
_DIVIDER = "━━━━━━━━━━━━━━"
_TIMEZONE = ZoneInfo(settings.TIMEZONE)


def task_label(task: Task):
    icon = "✅" if task.is_done else "⬜️"
    title = normalize_whitespace(task.title)
    if len(title) > 40:
        title = title[:39] + "…"
    return f"{icon}  {title}"


def task_text(task: Task):
    def build(description_html):
        status = "✅ <b>Completed</b>" if task.is_done else "⏳ <b>In progress</b>"
        return (
            f"📝 <b>{escape_html(task.title)}</b>\n\n"
            f"{description_html}\n\n"
            f"{_DIVIDER}\n"
            f"📅 <b>{format_date(task.date, reference=today(_TIMEZONE))}</b>\n"
            f"{status}"
        )

    description = task.description
    if description is None or not description.text.strip():
        return build("<i>No description provided.</i>")

    text = build(description.to_html())
    if len(text) > _MAX_TEXT:
        # Fall back to trimmed plain text when formatted text is too long.
        text = build(escape_html(description.text[:2500]) + "…")

    return text


async def show_menu(target: Message | CallbackQuery, user: User, notice=""):
    pending, done = await services.task_stats(user.id)
    if pending + done == 0:
        summary = "Your list is empty — the perfect moment to start something great ✨"
    else:
        summary = f"⏳ Pending: <b>{pending}</b>    ✅ Done: <b>{done}</b>"

    text = f"🗂 <b>Task Manager</b>\n\n{summary}\n\nWhat would you like to do?"
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [task_button("📋 My Tasks", Action.LIST)],
            [task_button("➕ Add Task", Action.ADD)],
        ]
    )
    await render_message(target, f"{notice}\n\n{text}".strip(), keyboard)


async def show_list(target: Message | CallbackQuery, user: User, page_number, notice=""):
    page = await paginate(
        lambda offset, limit: services.list_tasks(user.id, offset, limit),
        page=page_number,
        size=DEFAULT_PAGE_SIZE,
    )

    if page.is_empty:
        text = (
            "📭 <b>No tasks yet</b>\n\n"
            "Your to-do list is squeaky clean. "
            "Add your first task and get things moving! 🚀"
        )
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [task_button("➕ Add Task", Action.ADD)],
                [task_button("⬅️ Menu", Action.MENU)],
            ]
        )
        await render_message(target, f"{notice}\n\n{text}".strip(), keyboard)
        return

    rows = [
        [task_button(task_label(task), Action.VIEW, task.id, page.number)]
        for task in page.items
    ]
    navigation = pagination_row(
        page,
        callback_for=lambda n: task_callback_data(Action.LIST, page=n),
        noop_callback=task_callback_data(Action.NOOP),
    )
    if navigation:
        rows.append(navigation)
    rows.append(
        [task_button("➕ Add Task", Action.ADD), task_button("⬅️ Menu", Action.MENU)]
    )

    text = (
        "📋 <b>Your Tasks</b>\n"
        f"<i>{page.total} in total · "
        f"page {page.number + 1} of {page.pages}</i>\n\n"
        "Tap a task to open it 👇"
    )
    await render_message(
        target, f"{notice}\n\n{text}".strip(), InlineKeyboardMarkup(inline_keyboard=rows)
    )


async def show_task(
    target: Message | CallbackQuery, task: Task, page, notice="", toast: str | None = None
):
    if task.is_done:
        done_button = task_button("✅ Done  ·  tap to undo", Action.TOGGLE, task.id, page)
    else:
        done_button = task_button("☑️ Mark as done", Action.TOGGLE, task.id, page)

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [done_button],
            [
                task_button("🗑 Delete", Action.ASK_DELETE, task.id, page),
                task_button("✏️ Edit", Action.EDIT, task.id, page),
            ],
            [task_button("⬅️ Back to list", Action.LIST, page=page)],
        ]
    )
    await render_message(
        target, f"{notice}\n\n{task_text(task)}".strip(), keyboard, toast=toast
    )


async def show_task_missing(target: Message | CallbackQuery, page=0):
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[task_button("⬅️ Back to list", Action.LIST, page=page)]]
    )
    await render_message(
        target, "🔍 <b>Task not found</b>\nIt may have been deleted already.", keyboard
    )


async def ask_description(target: Message | CallbackQuery):
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [task_button("⏭ Skip", Action.SKIP)],
            [task_button("❌ Cancel", Action.MENU)],
        ]
    )
    await render_message(
        target,
        "📝 <b>Almost there!</b>\n\nNow add a <b>description</b> — "
        "details, links, notes… "
        "anything that helps future-you.\n"
        "<i>Your formatting (bold, links, …) is kept.</i>",
        keyboard,
    )
