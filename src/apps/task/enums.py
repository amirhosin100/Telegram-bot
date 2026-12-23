"""Actions supported by the task menu."""

from enum import StrEnum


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
