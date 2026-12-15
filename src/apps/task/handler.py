from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.context import FSMContext


class TaskState(StatesGroup):
    name = State()
    description = State()


router = Router(name="task")


@router.message(Command("task"))
async def initial_message(message: Message, state: FSMContext):
    await state.set_state(TaskState.name)
    await message.answer("please send task name: ")


@router.message(TaskState.name)
async def get_name(message: Message, state: FSMContext):
    name = message.text
    if not name:
        await message.answer("name must not be empty! \n please send it agian :")
        return

    await state.update_data(name=name)
    await state.set_state(TaskState.description)

    await message.answer("please send task description : ")


@router.message(TaskState.description)
async def get_description(message: Message, state: FSMContext):
    description = message.text
    if not description:
        await message.answer("description must not be empty! \n please send it agian :")
        return

    await state.update_data(description=description)
    await state.clear()

    await message.answer("good , information is saved :)")
