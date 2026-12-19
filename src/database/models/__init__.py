"""Import every ORM model module here.

Alembic autogenerate only sees models that have been imported, so each new
model file must be imported in this package, e.g.:

    from database.models.task import Task  # noqa: F401
"""

from apps.account.models import User  # noqa: F401
from apps.task.models import Task  # noqa: F401
from database.base import Base

__all__ = ["Base", "Task", "User"]
