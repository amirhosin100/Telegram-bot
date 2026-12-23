from aiogram.types import User as TgUser
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from apps.account.models import User
from config import settings
from database.session import session_scope
from utils.admin import is_admin_id


async def get_user_by_telegram_id(telegram_id) -> User | None:
    async with session_scope() as session:
        return await session.scalar(select(User).where(User.telegram_id == telegram_id))


async def get_or_create_user(tg_user: TgUser):
    user = await get_user_by_telegram_id(tg_user.id)
    if user is not None:
        return user

    try:
        async with session_scope() as session:
            user = User(
                telegram_id=tg_user.id,
                username=(tg_user.username or "")[:32],
                is_admin=False,
                first_name=tg_user.first_name[:64] if tg_user.first_name else None,
                last_name=tg_user.last_name[:64] if tg_user.last_name else None,
            )
            session.add(user)
            await session.flush()
            await session.refresh(user)
            return user
    except IntegrityError:
        user = await get_user_by_telegram_id(tg_user.id)
        if user is None:
            raise
        return user


async def promote_if_configured_admin(user: User):
    if user.is_admin or not is_admin_id(user.telegram_id, settings.ADMIN_IDS):
        return user

    async with session_scope() as session:
        db_user = await session.get(User, user.id)
        if db_user is None:
            return user

        db_user.is_admin = True
        return db_user
