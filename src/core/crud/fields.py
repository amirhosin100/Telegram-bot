"""Decide, from a SQLAlchemy model, how every column behaves in the bot.

Each mapped column becomes a ``FieldSpec`` that says whether the field is

* ``show``     - displayed when a record is viewed,
* ``create``   - asked from the user while a record is being created,
* ``edit``     - offered in the "edit" menu,
* ``required`` - must be answered on create (cannot be skipped).

Detection rules (first match wins):

    auto-generated primary key ........ show only
    column with ``onupdate`` .......... show only   (updated_at)
    date/datetime with a default ...... show only   (created_at)
    unsupported type (JSON, bytes...) . show only
    has a default or is nullable ...... create + edit, optional (can be skipped)
    anything else ..................... create + edit, required

Per-column override, next to the field definition::

    title: Mapped[str] = mapped_column(String(100), info={"bot": {"label": "Title"}})
    secret: Mapped[str] = mapped_column(info={"bot": {"show": False}})

Accepted ``bot`` keys: ``label``, ``prompt``, ``show``, ``create``, ``edit``.
A field with ``show: False`` is not editable unless you also set ``edit: True``.
"""

from __future__ import annotations

import enum
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Column
from sqlalchemy import inspect as sa_inspect

INFO_KEY = "bot"

_TRUE = {"1", "true", "yes", "y", "on"}
_FALSE = {"0", "false", "no", "n", "off"}
_SCALARS = (str, int, float, Decimal, date, uuid.UUID)  # bool/datetime are subclasses


def humanize(name: str) -> str:
    """``created_at`` / ``IN_PROGRESS`` -> ``Created at`` / ``In progress``."""
    text = name.replace("_", " ").strip()
    return "ID" if text.lower() == "id" else text.capitalize()


def _is_enum(t: Any) -> bool:
    return isinstance(t, type) and issubclass(t, enum.Enum)


def _is_supported(t: Any) -> bool:
    return isinstance(t, type) and (issubclass(t, _SCALARS) or _is_enum(t))


@dataclass(frozen=True, slots=True)
class FieldSpec:
    name: str
    label: str
    python_type: type
    nullable: bool
    required: bool
    show: bool
    create: bool
    edit: bool
    is_pk: bool = False
    max_length: int | None = None
    tz_aware: bool = False
    prompt: str | None = None

    # -- input helpers -----------------------------------------------------
    def choices(self) -> list[tuple[str, str]] | None:
        """(value, label) pairs when the user should pick from buttons."""
        if self.python_type is bool:
            return [("1", "Yes"), ("0", "No")]
        if _is_enum(self.python_type):
            return [(m.name, humanize(m.name)) for m in self.python_type]
        return None

    @property
    def hint(self) -> str | None:
        t = self.python_type
        if t is bool:
            return "yes or no"
        if _is_enum(t):
            return None  # shown as buttons
        if issubclass(t, datetime):
            return "date and time, e.g. 2026-12-31 18:30"
        if issubclass(t, date):
            return "date, e.g. 2026-12-31"
        if issubclass(t, uuid.UUID):
            return "a UUID"
        if issubclass(t, int):
            return "a whole number"
        if issubclass(t, (float, Decimal)):
            return "a number"
        return None

    def parse(self, raw: str) -> Any:
        """Convert the user's text to the column's Python type (ValueError if invalid)."""
        text = raw.strip()
        if not text:
            raise ValueError("The value must not be empty.")
        t = self.python_type
        if not _is_supported(t):
            raise ValueError("This field type can't be entered in the bot.")
        try:
            value = self._convert(t, text)
        except (ValueError, InvalidOperation):
            options = ", ".join(label for _, label in self.choices() or [])
            expected = f"one of: {options}" if _is_enum(t) else self.hint or "a valid value"
            raise ValueError(f"Please send {expected}.") from None
        if isinstance(value, str) and self.max_length and len(value) > self.max_length:
            raise ValueError(f"Too long (max {self.max_length} characters).")
        return value

    def _convert(self, t: type, text: str) -> Any:
        if t is bool:
            low = text.lower()
            if low in _TRUE:
                return True
            if low in _FALSE:
                return False
            raise ValueError
        if _is_enum(t):
            low = text.lower()
            for member in t:
                if member.name.lower() == low or str(member.value).lower() == low:
                    return member
            raise ValueError
        if issubclass(t, datetime):
            return self._fix_tz(datetime.fromisoformat(text))
        if issubclass(t, date):
            return date.fromisoformat(text)
        if issubclass(t, uuid.UUID):
            return uuid.UUID(text)
        if issubclass(t, Decimal):
            return Decimal(text)
        if issubclass(t, int):
            return int(text)
        if issubclass(t, float):
            return float(text)
        return text

    def _fix_tz(self, value: datetime) -> datetime:
        """Match the column: naive input -> local tz for timestamptz, and vice versa."""
        if self.tz_aware and value.tzinfo is None:
            return value.astimezone()
        if not self.tz_aware and value.tzinfo is not None:
            return value.astimezone().replace(tzinfo=None)
        return value


def format_value(value: Any) -> str:
    """Human readable text for a stored value."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "✅ Yes" if value else "❌ No"
    if isinstance(value, enum.Enum):
        return humanize(value.name)
    if isinstance(value, datetime):
        local = value.astimezone() if value.tzinfo else value
        return local.strftime("%Y-%m-%d %H:%M")
    return str(value)


def _python_type(column: Column) -> type:
    try:
        return column.type.python_type
    except NotImplementedError:
        return object


def build_fields(model: type) -> list[FieldSpec]:
    """Introspect ``model`` and return one FieldSpec per mapped column (model order)."""
    specs: list[FieldSpec] = []
    for prop in sa_inspect(model).column_attrs:
        column = prop.columns[0]
        if not isinstance(column, Column):
            continue  # SQL expressions (column_property) are not editable

        py_type = _python_type(column)
        has_default = column.default is not None or column.server_default is not None
        is_pk = column.primary_key
        auto_pk = is_pk and (
            has_default
            or (issubclass(py_type, int) and column.autoincrement in (True, "auto"))
        )
        system = (
            auto_pk
            or column.onupdate is not None
            or column.server_onupdate is not None
            or (issubclass(py_type, date) and has_default)
        )
        supported = _is_supported(py_type)

        info = column.info.get(INFO_KEY, {})
        create = info.get("create", supported and not system)
        show = info.get("show", True)
        edit = info.get("edit", supported and not system and not is_pk and show)

        specs.append(
            FieldSpec(
                name=prop.key,
                label=info.get("label") or humanize(prop.key),
                python_type=py_type,
                nullable=bool(column.nullable),
                required=bool(create and not column.nullable and not has_default),
                show=show,
                create=create,
                edit=edit,
                is_pk=is_pk,
                max_length=getattr(column.type, "length", None) if py_type is str else None,
                tz_aware=bool(getattr(column.type, "timezone", False)),
                prompt=info.get("prompt"),
            )
        )
    return specs
