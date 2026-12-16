from apps.account.middlewares import UserAdminMiddleware
from apps.account.models import User
from core.crud import BotCRUD


class UserCRUD(BotCRUD[User]):
    """Admin-only CRUD handler for managing Telegram users."""

    model = User
    command = "user"
    middlewares = [UserAdminMiddleware()]
