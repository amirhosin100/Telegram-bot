"""Regression coverage for task conversations and shared helpers."""

import datetime as dt
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import EditMessageText
from aiogram.types import CallbackQuery, Message

from apps.task import handler, views
from apps.task.enums import Action
from apps.task.keyboards import TaskCallback, task_callback_data
from apps.task.states import AddTask, EditTask
from utils.dates import format_date, parse_date, today
from utils.telegram import render_message, warn_user
from utils.text import escape_html, normalize_whitespace


class DateTests(unittest.TestCase):
    def test_supported_date_formats(self):
        for raw in (
            "2026-12-31",
            " 2026/12/31 ",
            "2026.12.31",
            "۲۰۲۶/۱۲/۳۱",
            "٢٠٢٦-١٢-٣١",
            "2026-1-2",
        ):
            with self.subTest(raw=raw):
                expected = (
                    dt.date(2026, 1, 2)
                    if raw.endswith("1-2")
                    else (dt.date(2026, 12, 31))
                )
                self.assertEqual(parse_date(raw), expected)

    def test_invalid_dates(self):
        for raw in ("", "26-12-31", "2026-02-29", "2026-13-1", "tomorrow"):
            with self.subTest(raw=raw):
                self.assertIsNone(parse_date(raw))
        self.assertEqual(parse_date("2024-02-29"), dt.date(2024, 2, 29))

    def test_relative_labels(self):
        reference = dt.date(2026, 12, 31)
        for offset, label in ((-1, "Yesterday"), (0, "Today"), (1, "Tomorrow")):
            result = format_date(
                reference + dt.timedelta(days=offset), reference=reference
            )
            self.assertTrue(result.endswith(label))
        self.assertNotIn(
            " · ", format_date(reference + dt.timedelta(days=2), reference=reference)
        )

    def test_today_uses_supplied_timezone(self):
        timezone = ZoneInfo("Asia/Tehran")
        with patch("utils.dates.dt.datetime") as clock:
            clock.now.return_value.date.return_value = dt.date(2027, 1, 1)
            self.assertEqual(today(timezone), dt.date(2027, 1, 1))
            clock.now.assert_called_once_with(timezone)


class PresentationTests(unittest.TestCase):
    def test_callback_and_state_compatibility(self):
        for action in Action:
            payload = task_callback_data(action, task_id=42, page=3)
            self.assertEqual(payload, f"task:{action.value}:42:3:")
            self.assertEqual(TaskCallback.unpack(payload).action, action.value)
        for group in (AddTask, EditTask):
            for field in ("title", "date", "description"):
                self.assertEqual(getattr(group, field).state, f"{group.__name__}:{field}")

    def test_plain_text_is_escaped(self):
        self.assertEqual(escape_html('<b>&"'), '&lt;b&gt;&amp;"')
        self.assertEqual(normalize_whitespace("  a\n\t b  "), "a b")
        task = SimpleNamespace(
            title="<script>", date=dt.date(2026, 12, 31), is_done=False, description=None
        )
        self.assertIn("&lt;script&gt;", views.task_text(task))
        self.assertIn("No description provided", views.task_text(task))


class TelegramTests(unittest.IsolatedAsyncioTestCase):
    async def test_message_reply(self):
        message = MagicMock(spec=Message)
        message.answer = AsyncMock()
        await render_message(message, "<b>Hello</b>")
        message.answer.assert_awaited_once_with(
            "<b>Hello</b>", reply_markup=None, parse_mode="HTML"
        )

    async def test_callback_edit_and_toast(self):
        callback = MagicMock(spec=CallbackQuery)
        callback.answer = AsyncMock()
        callback.message = MagicMock(spec=Message)
        callback.message.edit_text = AsyncMock()
        await render_message(callback, "Updated", toast="Saved")
        callback.answer.assert_awaited_once_with("Saved")
        callback.message.edit_text.assert_awaited_once_with(
            "Updated", reply_markup=None, parse_mode="HTML"
        )

    async def test_only_unchanged_message_errors_are_ignored(self):
        callback = MagicMock(spec=CallbackQuery)
        callback.answer = AsyncMock()
        callback.message = MagicMock(spec=Message)
        for reason in ("message is not modified", "message can't be edited"):
            error = TelegramBadRequest(
                method=EditMessageText(text="Text"), message=reason
            )
            callback.message.edit_text = AsyncMock(side_effect=error)
            if reason == "message is not modified":
                await render_message(callback, "Text")
            else:
                with self.assertRaises(TelegramBadRequest):
                    await render_message(callback, "Text")

    async def test_inaccessible_message_falls_back_to_direct_message(self):
        callback = MagicMock(spec=CallbackQuery)
        callback.answer = AsyncMock()
        callback.message = None
        callback.from_user = SimpleNamespace(id=42)
        callback.bot.send_message = AsyncMock()
        await render_message(callback, "Text")
        callback.bot.send_message.assert_awaited_once_with(
            42, "Text", reply_markup=None, parse_mode="HTML"
        )

    async def test_warnings_use_alerts_for_callbacks(self):
        callback = MagicMock(spec=CallbackQuery)
        callback.answer = AsyncMock()
        await warn_user(callback, "Invalid date")
        callback.answer.assert_awaited_once_with("Invalid date", show_alert=True)


class ConversationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.storage = MemoryStorage()
        self.state = FSMContext(
            storage=self.storage, key=StorageKey(bot_id=1, chat_id=2, user_id=3)
        )
        self.user = SimpleNamespace(id=3)
        self.message = SimpleNamespace(text="  Buy\n milk  ")

    async def asyncTearDown(self):
        await self.storage.close()

    async def test_add_title_and_date_transition(self):
        with patch.object(handler, "render_message", new_callable=AsyncMock):
            await handler.add_title(self.message, self.state)
        self.assertEqual(await self.state.get_state(), AddTask.date.state)
        self.assertEqual(await self.state.get_data(), {"title": "Buy milk"})

        self.message.text = "۲۰۲۶/۱۲/۳۱"
        with patch.object(handler, "ask_description", new_callable=AsyncMock):
            await handler.add_date(self.message, self.state)
        self.assertEqual(await self.state.get_state(), AddTask.description.state)
        self.assertEqual((await self.state.get_data())["date"], "2026-12-31")

    async def test_invalid_date_keeps_state(self):
        await self.state.set_state(AddTask.date)
        self.message.text = "2026-02-30"
        with patch.object(handler, "warn_user", new_callable=AsyncMock) as warn:
            await handler.add_date(self.message, self.state)
        warn.assert_awaited_once()
        self.assertEqual(await self.state.get_state(), AddTask.date.state)

    async def test_edit_preserves_owner_task_and_page(self):
        await self.state.set_state(EditTask.title)
        await self.state.update_data(task_id=42, page=3)
        task = object()
        with (
            patch.object(
                handler.services, "update_task", new_callable=AsyncMock, return_value=task
            ) as update,
            patch.object(handler, "show_task", new_callable=AsyncMock) as show,
        ):
            await handler.edit_title(self.message, self.state, self.user)
        update.assert_awaited_once_with(3, 42, title="Buy milk")
        show.assert_awaited_once_with(self.message, task, 3, "✅ <b>Title updated!</b>")
        self.assertIsNone(await self.state.get_state())
        self.assertEqual(await self.state.get_data(), {})

    async def test_missing_task_after_edit(self):
        await self.state.update_data(task_id=42, page=3)
        with (
            patch.object(
                handler.services, "update_task", new_callable=AsyncMock, return_value=None
            ),
            patch.object(handler, "show_task_missing", new_callable=AsyncMock) as missing,
        ):
            await handler.edit_title(self.message, self.state, self.user)
        missing.assert_awaited_once_with(self.message, 3)


if __name__ == "__main__":
    unittest.main()
