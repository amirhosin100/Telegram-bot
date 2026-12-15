import asyncio
from config import settings
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message
from apps.task.handler import router
from config.logging import get_logger

logger = get_logger(__name__)

bot = Bot(token=settings.TELEGRAM_TOKEN)
dp = Dispatcher()

dp.include_router(router)

@dp.message(CommandStart())
async def start_message(message:Message):
    await message.answer(
        "Hi I am amirhossein bot. If you'er AmirHossein, I'll do anything you need",
    )


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

