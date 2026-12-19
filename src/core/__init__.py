"""Reusable building blocks shared across the bot."""

from core.crud import BotCRUD, CrudCallback, FieldSpec, Repository, build_fields
from core.formatting import AbstractFormattedText, FormattedText, FormattedTextType
from core.pagination import DEFAULT_PAGE_SIZE, Page, paginate, pagination_row

__all__ = [
    "DEFAULT_PAGE_SIZE",
    "AbstractFormattedText",
    "BotCRUD",
    "CrudCallback",
    "FieldSpec",
    "FormattedText",
    "FormattedTextType",
    "Page",
    "Repository",
    "build_fields",
    "paginate",
    "pagination_row",
]
