"""Generic Telegram CRUD for SQLAlchemy models. See README.md in this folder."""

from core.crud.base import BotCRUD, CrudCallback
from core.crud.fields import FieldSpec, build_fields
from core.crud.repository import Repository

__all__ = ["BotCRUD", "CrudCallback", "FieldSpec", "Repository", "build_fields"]
