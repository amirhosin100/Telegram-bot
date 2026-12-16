# `core.crud` — generic CRUD for Telegram

Subclass one class with a SQLAlchemy model and get **create, list, view, edit and delete**
in Telegram (aiogram 3, inline buttons + FSM). No per-model handler code.

The module decides **by itself** which fields are

- **shown** when a record is viewed,
- **asked** from the user when a record is created,
- **editable** afterwards,

by inspecting the model's columns. You can override any decision.

---

## Folder layout

```
core/crud/
├── __init__.py     public exports: BotCRUD, CrudCallback, FieldSpec, Repository, build_fields
├── base.py         BotCRUD (the abstract class), CrudCallback, Action
├── fields.py       FieldSpec, build_fields, format_value, humanize  (field detection + parsing)
├── repository.py   Repository  (generic async database access)
└── README.md
```

How the pieces connect:

```
Model ──build_fields()──► list[FieldSpec] ──┐
                                            ├──► BotCRUD ──► aiogram Router
Model ──► Repository (create/get/list/...) ─┘
```

---

## Quick start

1. Define the model (nothing special needed):

```python
# database/models/task.py
import enum
from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column
from database.base import Base
from database.mixins import TimestampMixin


class Priority(enum.Enum):
    LOW = "low"
    HIGH = "high"


class Task(TimestampMixin, Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[Priority] = mapped_column(default=Priority.LOW)
```

   Import it in `database/models/__init__.py` and create an Alembic migration, as for any model.

2. Subclass `BotCRUD`:

```python
# apps/task/handler.py
from core.crud import BotCRUD
from database.models.task import Task


class TaskCRUD(BotCRUD[Task]):
    model = Task          # the only required line
    command = "task"      # optional: the /task command (default: model name lowercased)
```

3. Register the router:

```python
# main.py
from apps.task.handler import TaskCRUD

dp.include_router(TaskCRUD().router)
```

Send `/task` to the bot. For the model above it will:

- **Create:** ask `name` (required), then `description` (optional, Skip button), then `priority` (buttons).
  `id`, `created_at` and `updated_at` are never asked.
- **View:** show all fields, with Edit / Delete buttons.
- **Edit:** list `name`, `description`, `priority` (not `id` or timestamps).
- **Delete:** ask for confirmation first.

---

## How fields are detected (`fields.py`)

`build_fields(model)` returns one `FieldSpec` per mapped column, in model order.
Rules, first match wins:

| Column | show | create | edit | required on create |
|---|---|---|---|---|
| Auto-generated primary key (autoincrement int, or has a default) | yes | no | no | – |
| Has `onupdate` (e.g. `updated_at`) | yes | no | no | – |
| `date`/`datetime` with a default (e.g. `created_at`) | yes | no | no | – |
| Unsupported type (JSON, bytes, ...) | yes | no | no | – |
| Has a default (Python or server) | yes | yes | yes | no (Skip button) |
| Nullable | yes | yes | yes | no (Skip button) |
| Anything else | yes | yes | yes | **yes** |

A primary key that is *not* auto-generated (e.g. a string code) is asked on create but is never editable.

Supported types: `str`, `int`, `float`, `Decimal`, `bool`, `date`, `datetime`, `UUID`, and `Enum`.
Relationships are ignored; foreign-key columns are treated as plain values (the user types the id).

### Overriding detection

**Per column**, next to the field definition, with `info={"bot": {...}}`:

```python
secret: Mapped[str | None] = mapped_column(info={"bot": {"show": False}})
title: Mapped[str] = mapped_column(String(80), info={"bot": {"label": "Task title", "prompt": "What is the task called?"}})
```

| key | meaning |
|---|---|
| `label` | name shown to the user (default: column name, humanized) |
| `prompt` | question text when asking for the value |
| `show` / `create` / `edit` | force the decision (`bool`) |

A field with `show: False` is not editable unless you also set `edit: True`.

**Per handler**, on the subclass. These are explicit lists of attribute names; the order of a
list is the order the user sees (e.g. the order questions are asked in):

```python
class TaskCRUD(BotCRUD[Task]):
    model = Task
    create_fields = ["name", "priority"]       # ask only these, in this order
    edit_fields = ["name", "description"]
    show_fields = ["name", "priority", "created_at"]
    exclude_fields = ["secret"]                # remove from show, create and edit
```

An unknown name raises `ValueError` when the handler is created.

---

## Class reference

### `BotCRUD[ModelT]` (`base.py`)

Abstract class (`ABC`). Instantiate a subclass once and include its `.router`.

#### Configuration (class attributes, override in the subclass)

| Attribute | Default | Purpose |
|---|---|---|
| `model` | **abstract** | The SQLAlchemy model. In a subclass just write `model = Task`. |
| `command` | model name lowercased | Command that opens the menu, without the slash. Also used as the resource id in button data, so keep it short. |
| `title` | model name | Display name in messages. |
| `page_size` | `8` | Records per page in the list. |
| `show_fields` / `create_fields` / `edit_fields` | `None` (auto) | Explicit field lists, see above. |
| `exclude_fields` | `()` | Fields removed from show, create and edit. |
| `middlewares` | `()` | Sequence of aiogram middlewares applied to all message and callback query handlers on `router`. |

#### Attributes available on an instance

| Attribute | What it is |
|---|---|
| `router` | The aiogram `Router` to include in the dispatcher. |
| `repository` | The `Repository` for the model. |
| `resource` | The resolved command name. |
| `label` | The resolved display name. |
| `states` | A `StatesGroup` created for this handler with `creating` and `editing` states. |

#### Setup & methods

- `__init__(middlewares=None)` — builds the field specs, registers all handlers, and applies any class-level `middlewares` followed by any `middlewares` passed to the constructor.
- `add_middleware(*middlewares)` — registers one or more aiogram middlewares (`BaseMiddleware` or async middleware callables) on both `router.message` and `router.callback_query`.

#### Hooks (override these)

| Method | Purpose |
|---|---|
| `async prepare_create(data, user_id) -> dict` | Called just before the record is saved. `data` holds the parsed answers. Add values the user is not asked for, e.g. `data["owner_id"] = user_id`. |
| `item_label(obj) -> str` | Text of the list button for a record. Default: `#<pk> · <first shown text field>`. |
| `format_record(obj) -> str` | HTML text of the record view. Default: one `Label: value` line per shown field. Values are HTML-escaped by the default; escape them yourself if you override. |

#### Internal methods (you normally don't call these)

**Setup**

- `__init__()` builds the field specs, picks the show/create/edit lists, creates the FSM states and the router, and registers the handlers.
- `_select(flag, names)` returns the specs for `show`/`create`/`edit`: auto-detected, or the explicit list, minus `exclude_fields`.
- `_register()` registers every handler. Commands are registered before the value handlers so `/task` and `/cancel` are never mistaken for an answer. A catch-all callback handler is last and answers old buttons with "This button has expired".

**UI helpers**

- `_btn(text, action, **data)` builds an inline button carrying a `CrudCallback`.
- `_kb(rows)` wraps rows in an `InlineKeyboardMarkup`.
- `_render(target, text, markup)` answers a message, or edits the message a button was pressed on (falls back to a new message if the old one can't be edited).
- `_error(target, text)` shows a validation error: a reply for messages, a pop-up alert for buttons.

**Views**

- `_show_menu` — New / List buttons.
- `_show_list(target, page, notice)` — paginated list, newest first. If the last item of the last page was deleted it steps back one page.
- `_present(target, obj, notice)` — shows a record with Edit / Delete / Back.
- `_show_record(target, pk_raw, notice)` — loads a record by id, then `_present`; shows "Record not found" if it's gone.

**Create flow**

- `_prompt(spec)` is the question text, with a format hint for dates/numbers/bools.
- `_input_kb(spec, skip_label)` builds the keyboard: option buttons for bool/enum fields, an optional Skip/Clear button, and Cancel.
- `_ask_create(target, state)` asks the field at the current index, or finishes when none are left.
- `_finish_create(target, state)` parses the stored answers, calls `prepare_create`, saves, and shows the new record. On a database error it clears the flow and shows a message.

**Edit flow**

- `_finish_edit(target, state, pk_raw, spec, value)` saves one changed field and shows the updated record. On a database error the flow stays open so the user can retry or cancel.

**Shared answer handling**

- `_submit(target, state, raw, field="")` handles an answer from text or a button for both create and edit. `raw=None` means Skip (create) or Clear (edit). It parses the value, reports errors, ignores buttons from an earlier question (checked via `field`), and moves to the next step.

**Handlers** (all private, wired in `_register`)

| Handler | Trigger |
|---|---|
| `_cmd_menu` | `/<command>` — resets any open flow and shows the menu |
| `_cmd_cancel` | `/cancel` while a flow is open |
| `_on_text` | a text answer while a flow is open (text starting with `/` is ignored) |
| `_on_not_text` | a non-text message while a flow is open |
| `_cb_menu`, `_cb_list`, `_cb_show` | navigation buttons |
| `_cb_new` | start the create flow |
| `_cb_edit`, `_cb_edit_field` | choose which field to edit, then ask for the new value |
| `_cb_pick`, `_cb_skip` | option button (bool/enum) and Skip/Clear button |
| `_cb_ask_delete`, `_cb_delete` | delete confirmation and deletion |
| `_cb_cancel` | Cancel button: back to the record if editing, otherwise to the menu |
| `_cb_stale` | any other button of this resource (expired) |

---

### `CrudCallback` and `Action` (`base.py`)

`CrudCallback` is the aiogram `CallbackData` used by every button:

```
crud:<resource>:<action>:<pk>:<field>:<value>:<page>
```

| Field | Use |
|---|---|
| `resource` | which `BotCRUD` the button belongs to (so several handlers can coexist) |
| `action` | one of the `Action` values: `menu`, `list`, `show`, `new`, `edit`, `field`, `pick`, `skip`, `ask_del`, `delete`, `cancel` |
| `pk` | record id (as text) |
| `field` | field name |
| `value` | chosen option (`1`/`0` for bool, member name for enum) |
| `page` | list page number |

Telegram limits button data to 64 bytes, so keep `command` and enum member names short.
Do not use `:` inside string primary keys.

---

### `FieldSpec` (`fields.py`)

A frozen dataclass describing one column.

| Attribute | Meaning |
|---|---|
| `name` | attribute name on the model |
| `label` | text shown to the user |
| `python_type` | Python type of the column (`str`, `int`, an `Enum` class, ...) |
| `nullable` | the column accepts `NULL` |
| `required` | must be answered on create |
| `show`, `create`, `edit` | the detection results |
| `is_pk` | primary key |
| `max_length` | length limit for text columns (from `String(n)`) |
| `tz_aware` | the datetime column is `timezone=True` |
| `prompt` | custom question text, if set via `info` |

Methods:

- `choices() -> list[(value, label)] | None` — button options for `bool` and `Enum` fields, otherwise `None`.
- `hint` (property) — short format help such as `date, e.g. 2026-12-31`, or `None`.
- `parse(raw: str)` — converts the user's text to the column's Python type. Raises `ValueError` with a user-friendly message when the text is empty, has the wrong format, or is longer than `max_length`. Dates use ISO format. For datetimes, input without a timezone is treated as the server's local time for `timezone=True` columns; for other columns an input with a timezone is converted to local time and the timezone is dropped.

### Functions in `fields.py`

- `build_fields(model) -> list[FieldSpec]` — introspects the model (see detection rules).
- `format_value(value) -> str` — display text: `—` for `None`, `✅ Yes`/`❌ No`, humanized enum names, `YYYY-MM-DD HH:MM` for datetimes.
- `humanize(name) -> str` — `created_at` becomes `Created at`, `id` becomes `ID`.

---

### `Repository[ModelT]` (`repository.py`)

Generic async data access. Every method opens its own short transaction with `session_scope`
(commit on success, rollback on error). Composite primary keys are not supported (raises `ValueError`).

| Method | Returns |
|---|---|
| `pk_of(obj)` | the primary key value of an object |
| `async create(data: dict)` | the new object; reloaded so server defaults (`created_at`) are filled |
| `async get(pk)` | the object, or `None` |
| `async list_page(offset=, limit=)` | `(rows, total_count)`, newest first |
| `async update(pk, data: dict)` | the updated object (reloaded so `updated_at` is fresh), or `None` if missing |
| `async delete(pk)` | `True` if deleted, `False` if missing |

You can reuse it on its own: `Repository(Task).list_page(offset=0, limit=10)`.

---

### Middlewares

Pass aiogram middlewares on the subclass, at instantiation, or via `add_middleware()`:

```python
from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

class AdminOnlyMiddleware(BaseMiddleware):
    async def __call__(self, handler, event: TelegramObject, data: dict):
        if event.from_user and event.from_user.id == 123456789:
            return await handler(event, data)
        if isinstance(event, CallbackQuery):
            await event.answer("Admins only.", show_alert=True)
        elif isinstance(event, Message):
            await event.answer("Admins only.")
        return None


# 1. On the subclass:
class UserCRUD(BotCRUD[User]):
    model = User
    middlewares = [AdminOnlyMiddleware()]

# 2. Or at instantiation:
user_crud = UserCRUD(middlewares=[AdminOnlyMiddleware()])

# 3. Or after instantiation:
user_crud = UserCRUD()
user_crud.add_middleware(AdminOnlyMiddleware())
```

Middlewares are registered on `router.message.middleware` and `router.callback_query.middleware`, so they run only when one of this `BotCRUD` instance's handlers matches and do not affect unrelated commands or routers.

---

## Things to know

- **FSM storage:** answers are stored as raw text during the flow and parsed at the end, so it
  works with any aiogram storage (the default memory storage, or Redis). With memory storage an
  unfinished flow is lost when the bot restarts; old buttons then answer "This button has expired".
- **No access control by default:** anyone who can message the bot can create, edit and delete records. Attach an auth middleware via `middlewares` / `add_middleware()` to restrict access (see [Middlewares](#middlewares)).
- **Command clash:** the handler owns `/<command>`. Don't also register another handler for the
  same command (for example the old `apps/task/handler.py` using `/task`).
- **Text starting with `/`** can't be entered as a value, because it is treated as a command.
- **Telegram limits:** values are cut to 1000 characters in the record view to stay under the
  4096-character message limit.
- **Several models:** create one subclass per model with a different `command`; they don't interfere.
