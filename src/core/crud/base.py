"""``BotCRUD``: subclass it with a model and get create / list / show / edit / delete
in Telegram (aiogram 3, inline buttons + FSM) with no per-model handler code.

    class TaskCRUD(BotCRUD[Task]):
        model = Task              # the only required line
        command = "task"          # optional, defaults to the model name lowercased

    dp.include_router(TaskCRUD().router)

Which fields are shown / asked on create / editable is detected from the model
(see ``core.crud.fields``). Override per handler with ``show_fields``, ``create_fields``,
``edit_fields`` (explicit lists, also define the order) or ``exclude_fields``.
"""

from __future__ import annotations

import html
import math
from abc import ABC, abstractmethod
from collections.abc import Sequence
from enum import StrEnum
from typing import Any, ClassVar

from aiogram import F, Router
from aiogram.dispatcher.event.bases import MiddlewareType
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.exc import SQLAlchemyError

from config.logging import get_logger
from core.crud.fields import FieldSpec, build_fields, format_value
from core.crud.repository import Repository
from database import Base

logger = get_logger(__name__)

_MAX_VALUE_CHARS = 1000  # keep messages under Telegram's 4096 limit


class Action(StrEnum):
    MENU = "menu"
    LIST = "list"
    SHOW = "show"
    NEW = "new"
    EDIT = "edit"
    EDIT_FIELD = "field"
    PICK = "pick"
    SKIP = "skip"
    ASK_DELETE = "ask_del"
    DELETE = "delete"
    CANCEL = "cancel"


class CrudCallback(CallbackData, prefix="crud"):
    resource: str
    action: str
    pk: str = ""
    field: str = ""
    value: str = ""
    page: int = 0


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=False)


class BotCRUD[ModelT: Base](ABC):
    # ---- configuration (override in subclasses) ---------------------------
    command: ClassVar[str | None] = None  # "/task"; default: model name lowercased
    title: ClassVar[str | None] = None  # display name; default: model name
    page_size: ClassVar[int] = 8
    show_fields: ClassVar[Sequence[str] | None] = None
    create_fields: ClassVar[Sequence[str] | None] = None
    edit_fields: ClassVar[Sequence[str] | None] = None
    exclude_fields: ClassVar[Sequence[str]] = ()
    middlewares: ClassVar[Sequence[MiddlewareType[Any]]] = ()

    @property
    @abstractmethod
    def model(self) -> type[ModelT]:
        """The SQLAlchemy model to manage (in a subclass: ``model = Task``)."""

    # ---- hooks -----------------------------------------------------------
    async def prepare_create(self, data: dict[str, Any], user_id: int | None) -> dict[str, Any]:
        """Add values the user isn't asked for (e.g. ``data["owner_id"] = user_id``)."""
        return data

    def item_label(self, obj: ModelT) -> str:
        """Button text for a record in the list."""
        pk = self.repository.pk_of(obj)
        for spec in self._show:
            if not spec.is_pk and spec.python_type is str:
                text = " ".join(str(getattr(obj, spec.name) or "").split())
                if text:
                    return f"#{pk} · {text[:36]}"
        return f"{self.label} #{pk}"

    def format_record(self, obj: ModelT) -> str:
        """HTML text of one record (only the ``show`` fields)."""
        lines = [f"<b>{_esc(self.label)}</b>"]
        for spec in self._show:
            value = format_value(getattr(obj, spec.name))[:_MAX_VALUE_CHARS]
            lines.append(f"<b>{_esc(spec.label)}:</b> {_esc(value)}")
        return "\n".join(lines)

    # ---- setup -----------------------------------------------------------
    def __init__(self, middlewares: Sequence[MiddlewareType[Any]] | None = None) -> None:
        model = self.model
        self.resource = (self.command or model.__name__).lower().lstrip("/")
        self.label = self.title or model.__name__
        self.repository: Repository[ModelT] = Repository(model)

        self._specs = build_fields(model)
        self._by_name = {s.name: s for s in self._specs}
        self._show = self._select("show", self.show_fields)
        self._create = self._select("create", self.create_fields)
        self._edit = self._select("edit", self.edit_fields)
        self._pk_spec = next(s for s in self._specs if s.is_pk)

        self.states = type(
            f"Crud_{self.resource}", (StatesGroup,), {"creating": State(), "editing": State()}
        )
        self.router = Router(name=f"crud-{self.resource}")
        self._register()
        self.add_middleware(*self.middlewares, *(middlewares or ()))

    def add_middleware(self, *middlewares: MiddlewareType[Any]) -> None:
        """Apply aiogram middlewares to this CRUD router's message and callback handlers."""
        for middleware in middlewares:
            self.router.message.middleware.register(middleware)
            self.router.callback_query.middleware.register(middleware)

    def _select(self, flag: str, names: Sequence[str] | None) -> list[FieldSpec]:
        if names is None:
            specs = [s for s in self._specs if getattr(s, flag)]
        else:
            unknown = [n for n in names if n not in self._by_name]
            if unknown:
                raise ValueError(f"{type(self).__name__}.{flag}_fields: unknown field(s) {unknown}")
            specs = [self._by_name[n] for n in names]
        return [s for s in specs if s.name not in self.exclude_fields]

    def _register(self) -> None:
        r = self.router
        res = self.resource
        in_flow = StateFilter(self.states.creating, self.states.editing)

        def cb(action: Action):
            return CrudCallback.filter((F.resource == res) & (F.action == action))

        # Commands first, so "/task" or "/cancel" are never taken as a field value.
        r.message.register(self._cmd_menu, Command(res))
        r.message.register(self._cmd_cancel, Command("cancel"), in_flow)
        r.message.register(self._on_text, in_flow, F.text, ~F.text.startswith("/"))
        r.message.register(self._on_not_text, in_flow, ~F.text)

        r.callback_query.register(self._cb_menu, cb(Action.MENU))
        r.callback_query.register(self._cb_list, cb(Action.LIST))
        r.callback_query.register(self._cb_show, cb(Action.SHOW))
        r.callback_query.register(self._cb_new, cb(Action.NEW))
        r.callback_query.register(self._cb_edit, cb(Action.EDIT))
        r.callback_query.register(self._cb_edit_field, cb(Action.EDIT_FIELD))
        r.callback_query.register(self._cb_pick, cb(Action.PICK), in_flow)
        r.callback_query.register(self._cb_skip, cb(Action.SKIP), in_flow)
        r.callback_query.register(self._cb_ask_delete, cb(Action.ASK_DELETE))
        r.callback_query.register(self._cb_delete, cb(Action.DELETE))
        r.callback_query.register(self._cb_cancel, cb(Action.CANCEL))
        # Last: any other button of this resource (e.g. pressed after a restart).
        r.callback_query.register(self._cb_stale, CrudCallback.filter(F.resource == res))

    # ---- ui helpers ------------------------------------------------------
    def _btn(self, text: str, action: Action, **data: Any) -> InlineKeyboardButton:
        cb = CrudCallback(resource=self.resource, action=action, **data)
        return InlineKeyboardButton(text=text, callback_data=cb.pack())

    @staticmethod
    def _kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=rows)

    async def _render(
        self, target: Message | CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None
    ) -> None:
        """Answer a message, or edit the message a button was pressed on."""
        if isinstance(target, CallbackQuery):
            await target.answer()
            if isinstance(target.message, Message):
                try:
                    await target.message.edit_text(
                        text, reply_markup=markup, parse_mode=ParseMode.HTML
                    )
                except TelegramBadRequest as exc:
                    if "message is not modified" not in str(exc):
                        raise
            else:  # message too old to edit
                await target.bot.send_message(
                    target.from_user.id, text, reply_markup=markup, parse_mode=ParseMode.HTML
                )
        else:
            await target.answer(text, reply_markup=markup, parse_mode=ParseMode.HTML)

    @staticmethod
    async def _error(target: Message | CallbackQuery, text: str) -> None:
        if isinstance(target, CallbackQuery):
            await target.answer(text, show_alert=True)
        else:
            await target.answer(f"⚠️ {text}\nTry again or send /cancel.")

    # ---- menu / list / show ----------------------------------------------
    async def _show_menu(self, target: Message | CallbackQuery) -> None:
        kb = self._kb([[self._btn("➕ New", Action.NEW), self._btn("📋 List", Action.LIST)]])
        await self._render(target, f"📁 <b>{_esc(self.label)}</b>\nWhat would you like to do?", kb)

    async def _show_list(
        self, target: Message | CallbackQuery, page: int, notice: str = ""
    ) -> None:
        page = max(page, 0)
        items, total = await self.repository.list_page(
            offset=page * self.page_size, limit=self.page_size
        )
        pages = max(math.ceil(total / self.page_size), 1)
        if not items and page > 0:  # last item of the last page was deleted
            return await self._show_list(target, pages - 1, notice)

        rows = [
            [self._btn(self.item_label(o), Action.SHOW, pk=str(self.repository.pk_of(o)))]
            for o in items
        ]
        if pages > 1:
            nav = []
            if page > 0:
                nav.append(self._btn("◀", Action.LIST, page=page - 1))
            if page < pages - 1:
                nav.append(self._btn("▶", Action.LIST, page=page + 1))
            rows.append(nav)
        rows.append([self._btn("➕ New", Action.NEW), self._btn("⬅ Menu", Action.MENU)])

        head = f"📋 <b>{_esc(self.label)}</b> ({total} total, page {page + 1}/{pages})"
        body = head if items else f"📋 <b>{_esc(self.label)}</b>\nNo records yet."
        await self._render(target, f"{notice}\n\n{body}".strip(), self._kb(rows))

    async def _present(self, target: Message | CallbackQuery, obj: ModelT, notice: str = "") -> None:
        pk = str(self.repository.pk_of(obj))
        rows = [
            [self._btn("✏️ Edit", Action.EDIT, pk=pk), self._btn("🗑 Delete", Action.ASK_DELETE, pk=pk)],
            [self._btn("⬅ Back to list", Action.LIST)],
        ]
        text = self.format_record(obj)
        await self._render(target, f"{notice}\n\n{text}".strip(), self._kb(rows))

    async def _show_record(self, target: Message | CallbackQuery, pk_raw: str, notice: str = "") -> None:
        obj = await self.repository.get(self._pk_spec.parse(pk_raw))
        if obj is None:
            kb = self._kb([[self._btn("⬅ Back to list", Action.LIST)]])
            await self._render(target, "⚠️ Record not found.", kb)
        else:
            await self._present(target, obj, notice)

    # ---- create flow -----------------------------------------------------
    def _prompt(self, spec: FieldSpec) -> str:
        text = spec.prompt or f"Please send <b>{_esc(spec.label.lower())}</b>"
        if spec.hint:
            text += f" ({_esc(spec.hint)})"
        return text + ":"

    def _input_kb(self, spec: FieldSpec, *, skip_label: str | None) -> InlineKeyboardMarkup:
        rows: list[list[InlineKeyboardButton]] = []
        buttons = [
            self._btn(label, Action.PICK, field=spec.name, value=value)
            for value, label in spec.choices() or []
        ]
        rows += [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
        if skip_label:
            rows.append([self._btn(skip_label, Action.SKIP, field=spec.name)])
        rows.append([self._btn("❌ Cancel", Action.CANCEL)])
        return self._kb(rows)

    async def _ask_create(self, target: Message | CallbackQuery, state: FSMContext) -> None:
        index = (await state.get_data())["index"]
        if index >= len(self._create):
            return await self._finish_create(target, state)
        spec = self._create[index]
        await state.set_state(self.states.creating)
        text = f"<i>({index + 1}/{len(self._create)})</i> {self._prompt(spec)}"
        if not spec.required:
            text += "\n<i>Optional.</i>"
        await self._render(target, text, self._input_kb(spec, skip_label=None if spec.required else "⏭ Skip"))

    async def _finish_create(self, target: Message | CallbackQuery, state: FSMContext) -> None:
        data = await state.get_data()
        await state.clear()
        values = {name: self._by_name[name].parse(raw) for name, raw in data["values"].items()}
        user_id = target.from_user.id if target.from_user else None
        try:
            obj = await self.repository.create(await self.prepare_create(values, user_id))
        except SQLAlchemyError:
            logger.exception("Could not create %s", self.label)
            kb = self._kb([[self._btn("⬅ Menu", Action.MENU)]])
            await self._render(target, "⚠️ Could not save the record.", kb)
            return
        await self._present(target, obj, "✅ Created")

    # ---- edit flow -------------------------------------------------------
    async def _finish_edit(
        self, target: Message | CallbackQuery, state: FSMContext, pk_raw: str, spec: FieldSpec, value: Any
    ) -> None:
        try:
            obj = await self.repository.update(self._pk_spec.parse(pk_raw), {spec.name: value})
        except SQLAlchemyError:
            logger.exception("Could not update %s", self.label)
            await self._error(target, "Could not save the change.")
            return  # stay in the flow so the user can retry or cancel
        await state.clear()
        if obj is None:
            await self._show_record(target, pk_raw)
        else:
            await self._present(target, obj, "✅ Updated")

    # ---- shared answer handling (create + edit) --------------------------
    async def _submit(
        self, target: Message | CallbackQuery, state: FSMContext, raw: str | None, field: str = ""
    ) -> None:
        """``raw`` is the user's answer; ``None`` means skip (create) / clear (edit)."""
        data = await state.get_data()
        creating = await state.get_state() == self.states.creating.state
        spec = self._create[data["index"]] if creating else self._by_name[data["field"]]

        if field and field != spec.name:  # button from an earlier question
            return await self._error(target, "This button has expired.")

        if raw is None:
            if not (not spec.required if creating else spec.nullable):
                return await self._error(target, "This field is required.")
            value = None
        else:
            try:
                value = spec.parse(raw)
            except ValueError as exc:
                return await self._error(target, str(exc))

        if creating:
            values = dict(data["values"])
            if raw is not None:
                values[spec.name] = raw  # raw text: keeps FSM data JSON-serialisable
            await state.update_data(values=values, index=data["index"] + 1)
            await self._ask_create(target, state)
        else:
            await self._finish_edit(target, state, data["pk"], spec, value)

    # ---- handlers --------------------------------------------------------
    async def _cmd_menu(self, message: Message, state: FSMContext) -> None:
        await state.clear()
        await self._show_menu(message)

    async def _cmd_cancel(self, message: Message, state: FSMContext) -> None:
        await state.clear()
        await message.answer("Cancelled.")

    async def _on_text(self, message: Message, state: FSMContext) -> None:
        await self._submit(message, state, message.text)

    async def _on_not_text(self, message: Message) -> None:
        await self._error(message, "Please send a text message.")

    async def _cb_menu(self, callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await self._show_menu(callback)

    async def _cb_list(self, callback: CallbackQuery, callback_data: CrudCallback) -> None:
        await self._show_list(callback, callback_data.page)

    async def _cb_show(self, callback: CallbackQuery, callback_data: CrudCallback) -> None:
        await self._show_record(callback, callback_data.pk)

    async def _cb_new(self, callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await state.update_data(values={}, index=0)
        await self._ask_create(callback, state)

    async def _cb_edit(self, callback: CallbackQuery, callback_data: CrudCallback) -> None:
        if not self._edit:
            return await callback.answer("This record has no editable fields.", show_alert=True)
        pk = callback_data.pk
        rows = [[self._btn(f"✏️ {s.label}", Action.EDIT_FIELD, pk=pk, field=s.name)] for s in self._edit]
        rows.append([self._btn("⬅ Back", Action.SHOW, pk=pk)])
        await self._render(callback, "Which field do you want to edit?", self._kb(rows))

    async def _cb_edit_field(
        self, callback: CallbackQuery, callback_data: CrudCallback, state: FSMContext
    ) -> None:
        spec = self._by_name.get(callback_data.field)
        if spec is None or spec.name not in {s.name for s in self._edit}:
            return await callback.answer("Unknown field.", show_alert=True)
        obj = await self.repository.get(self._pk_spec.parse(callback_data.pk))
        if obj is None:
            return await self._show_record(callback, callback_data.pk)

        await state.clear()
        await state.set_state(self.states.editing)
        await state.update_data(pk=callback_data.pk, field=spec.name)
        current = _esc(format_value(getattr(obj, spec.name))[:_MAX_VALUE_CHARS])
        text = f"{self._prompt(spec)}\n<i>Current: {current}</i>"
        await self._render(callback, text, self._input_kb(spec, skip_label="🧹 Clear value" if spec.nullable else None))

    async def _cb_pick(self, callback: CallbackQuery, callback_data: CrudCallback, state: FSMContext) -> None:
        await self._submit(callback, state, callback_data.value, callback_data.field)

    async def _cb_skip(self, callback: CallbackQuery, callback_data: CrudCallback, state: FSMContext) -> None:
        await self._submit(callback, state, None, callback_data.field)

    async def _cb_ask_delete(self, callback: CallbackQuery, callback_data: CrudCallback) -> None:
        pk = callback_data.pk
        kb = self._kb([[self._btn("🗑 Yes, delete", Action.DELETE, pk=pk), self._btn("⬅ No", Action.SHOW, pk=pk)]])
        await self._render(callback, "Delete this record? This can't be undone.", kb)

    async def _cb_delete(self, callback: CallbackQuery, callback_data: CrudCallback) -> None:
        try:
            deleted = await self.repository.delete(self._pk_spec.parse(callback_data.pk))
        except SQLAlchemyError:
            logger.exception("Could not delete %s", self.label)
            return await callback.answer("Could not delete the record.", show_alert=True)
        await self._show_list(callback, 0, "🗑 Deleted" if deleted else "⚠️ Record not found.")

    async def _cb_cancel(self, callback: CallbackQuery, state: FSMContext) -> None:
        data = await state.get_data()
        await state.clear()
        if data.get("pk"):  # was editing: go back to the record
            await self._show_record(callback, data["pk"])
        else:
            await self._show_menu(callback)

    async def _cb_stale(self, callback: CallbackQuery) -> None:
        await callback.answer(f"This button has expired. Send /{self.resource} to start again.", show_alert=True)
