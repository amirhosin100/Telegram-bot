import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.types import CallbackQuery, Message
from sqlalchemy.exc import IntegrityError

from apps.account import services
from apps.account.middlewares import UserAdminMiddleware, UserMiddleware
from utils.telegram import resolve_telegram_user


class TelegramUserTests(unittest.TestCase):
    def test_user_resolution(self):
        event_user = object()
        context_user = object()
        event = SimpleNamespace(from_user=event_user)

        self.assertIs(
            resolve_telegram_user(event, {"event_from_user": context_user}), context_user
        )
        self.assertIs(resolve_telegram_user(event, {}), event_user)
        self.assertIsNone(resolve_telegram_user(object(), {}))


class MiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def test_user_is_loaded_and_promoted_before_handler(self):
        telegram_user = SimpleNamespace(id=42)
        event = SimpleNamespace(from_user=telegram_user)
        user = SimpleNamespace(is_admin=False)
        promoted = SimpleNamespace(is_admin=True)
        handler = AsyncMock(return_value="handled")
        data = {}

        with (
            patch.object(services, "get_or_create_user", return_value=user) as load,
            patch.object(services, "promote_if_configured_admin", return_value=promoted),
        ):
            result = await UserMiddleware()(handler, event, data)

        load.assert_awaited_once_with(telegram_user)
        self.assertIs(data["user"], promoted)
        handler.assert_awaited_once_with(event, data)
        self.assertEqual(result, "handled")

    async def test_event_without_user_passes_through(self):
        event = object()
        data = {}
        handler = AsyncMock()

        with patch.object(services, "get_or_create_user") as load:
            await UserMiddleware()(handler, event, data)

        load.assert_not_awaited()
        handler.assert_awaited_once_with(event, data)
        self.assertNotIn("user", data)

    async def test_missing_and_non_admin_users_are_denied(self):
        middleware = UserAdminMiddleware("Denied")
        for event_type in (Message, CallbackQuery):
            for user in (None, SimpleNamespace(is_admin=False)):
                with self.subTest(event_type=event_type, user=user):
                    event = MagicMock(spec=event_type)
                    event.from_user = None
                    event.answer = AsyncMock()
                    handler = AsyncMock()

                    await middleware(handler, event, {"user": user})

                    handler.assert_not_awaited()
                    if event_type is CallbackQuery:
                        event.answer.assert_awaited_once_with("Denied", show_alert=True)
                    else:
                        event.answer.assert_awaited_once_with("Denied")

    async def test_cached_admin_passes_without_database_lookup(self):
        event = object()
        data = {"user": SimpleNamespace(is_admin=True)}
        handler = AsyncMock(return_value="allowed")

        with patch.object(services, "get_user_by_telegram_id") as lookup:
            result = await UserAdminMiddleware()(handler, event, data)

        lookup.assert_not_awaited()
        handler.assert_awaited_once_with(event, data)
        self.assertEqual(result, "allowed")

    async def test_admin_can_be_loaded_from_database(self):
        event = SimpleNamespace(from_user=SimpleNamespace(id=42))
        handler = AsyncMock()
        data = {}

        with patch.object(
            services,
            "get_user_by_telegram_id",
            return_value=SimpleNamespace(is_admin=True),
        ) as lookup:
            await UserAdminMiddleware()(handler, event, data)

        lookup.assert_awaited_once_with(42)
        handler.assert_awaited_once_with(event, data)


class AccountServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_creation_conflict_returns_existing_user_or_reraises(self):
        telegram_user = SimpleNamespace(id=42)
        existing = object()
        error = IntegrityError("insert", {}, Exception("duplicate"))

        for winner in (existing, None):
            with self.subTest(winner=winner):
                session = MagicMock()
                session.__aenter__ = AsyncMock(side_effect=error)
                with (
                    patch.object(services, "session_scope", return_value=session),
                    patch.object(
                        services, "get_user_by_telegram_id", side_effect=[None, winner]
                    ),
                ):
                    if winner is None:
                        with self.assertRaises(IntegrityError):
                            await services.get_or_create_user(telegram_user)
                    else:
                        result = await services.get_or_create_user(telegram_user)
                        self.assertIs(result, existing)

    async def test_promotion_only_for_configured_non_admin_users(self):
        for is_admin, configured in ((False, False), (True, False), (True, True)):
            with self.subTest(is_admin=is_admin, configured=configured):
                user = SimpleNamespace(id=1, telegram_id=42, is_admin=is_admin)
                with (
                    patch.object(
                        services.settings, "ADMIN_IDS", {42} if configured else set()
                    ),
                    patch.object(services, "session_scope") as session,
                ):
                    self.assertIs(await services.promote_if_configured_admin(user), user)
                session.assert_not_called()

        user = SimpleNamespace(id=1, telegram_id=42, is_admin=False)
        stored = SimpleNamespace(is_admin=False)
        session = MagicMock()
        session.__aenter__.return_value = session
        session.get = AsyncMock(return_value=stored)
        with (
            patch.object(services.settings, "ADMIN_IDS", {42}),
            patch.object(services, "session_scope", return_value=session),
        ):
            result = await services.promote_if_configured_admin(user)

        self.assertIs(result, stored)
        self.assertTrue(stored.is_admin)


if __name__ == "__main__":
    unittest.main()
