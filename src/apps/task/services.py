"""Database access for tasks. Every query is scoped to the owning user."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select

from apps.task.models import Task
from core.formatting import FormattedText
from database.session import session_scope


async def list_tasks(user_id: int, offset: int, limit: int) -> tuple[Sequence[Task], int]:
    """Pending tasks first, then by day (soonest first), newest first within a day."""
    async with session_scope() as session:
        total = await session.scalar(
            select(func.count()).select_from(Task).where(Task.user_id == user_id)
        )
        rows = await session.scalars(
            select(Task)
            .where(Task.user_id == user_id)
            .order_by(Task.is_done.asc(), Task.date.asc(), Task.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(rows), total or 0


async def task_stats(user_id: int) -> tuple[int, int]:
    """Returns (pending, done) counts."""
    async with session_scope() as session:
        rows = await session.execute(
            select(Task.is_done, func.count()).where(Task.user_id == user_id).group_by(Task.is_done)
        )
        counts = {is_done: count for is_done, count in rows}
        return counts.get(False, 0), counts.get(True, 0)


async def get_task(user_id: int, task_id: int) -> Task | None:
    async with session_scope() as session:
        return await session.scalar(
            select(Task).where(Task.id == task_id, Task.user_id == user_id)
        )


async def create_task(
    user_id: int, title: str, day: dt.date, description: FormattedText | None
) -> Task:
    async with session_scope() as session:
        task = Task(
            user_id=user_id,
            title=title,
            description=description,
            date=day,
        )
        session.add(task)
        await session.flush()
        await session.refresh(task)
        return task


async def update_task(user_id: int, task_id: int, **values: Any) -> Task | None:
    async with session_scope() as session:
        task = await session.scalar(
            select(Task).where(Task.id == task_id, Task.user_id == user_id)
        )
        if task is None:
            return None
        for key, value in values.items():
            setattr(task, key, value)
        await session.flush()
        await session.refresh(task)
        return task


async def toggle_task(user_id: int, task_id: int) -> Task | None:
    async with session_scope() as session:
        task = await session.scalar(
            select(Task).where(Task.id == task_id, Task.user_id == user_id)
        )
        if task is None:
            return None
        task.is_done = not task.is_done
        await session.flush()
        await session.refresh(task)
        return task


async def delete_task(user_id: int, task_id: int) -> bool:
    async with session_scope() as session:
        task = await session.scalar(
            select(Task).where(Task.id == task_id, Task.user_id == user_id)
        )
        if task is None:
            return False
        await session.delete(task)
        return True
