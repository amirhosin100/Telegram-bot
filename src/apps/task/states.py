"""Conversation states for adding and editing tasks."""

from aiogram.fsm.state import State, StatesGroup


class AddTask(StatesGroup):
    title = State()
    date = State()
    description = State()


class EditTask(StatesGroup):
    title = State()
    date = State()
    description = State()
