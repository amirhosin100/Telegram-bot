import asyncio
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message
from apps.account.handler import UserCRUD
from apps.account.middlewares import UserMiddleware
from apps.task.handler import router
from config import settings
from config.logging import get_logger

logger = get_logger(__name__)

bot = Bot(token=settings.TELEGRAM_TOKEN)
dp = Dispatcher()

dp.update.outer_middleware(UserMiddleware())
dp.include_router(router)
dp.include_router(UserCRUD().router)

@dp.message(CommandStart())
async def start_message(message:Message):
    await message.answer(
        "Hi I am amirhossein bot. If you'er AmirHossein, I'll do anything you need",
    )


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

