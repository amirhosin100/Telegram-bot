"""Generic async data access used by BotCRUD (one short transaction per call)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy import inspect as sa_inspect

from database import Base, session_scope


class Repository[ModelT: Base]:
    def __init__(self, model: type[ModelT]) -> None:
        mapper = sa_inspect(model)
        if len(mapper.primary_key) != 1:
            raise ValueError(f"{model.__name__}: composite primary keys are not supported")
        self.model = model
        self.pk_name: str = mapper.get_property_by_column(mapper.primary_key[0]).key
        self._pk = getattr(model, self.pk_name)

    def pk_of(self, obj: ModelT) -> Any:
        return getattr(obj, self.pk_name)

    async def create(self, data: dict[str, Any]) -> ModelT:
        async with session_scope() as session:
            obj = self.model(**data)
            session.add(obj)
            await session.flush()
            await session.refresh(obj)  # load server-side defaults (created_at, ...)
            return obj

    async def get(self, pk: Any) -> ModelT | None:
        async with session_scope() as session:
            return await session.get(self.model, pk)

    async def list_page(self, *, offset: int, limit: int) -> tuple[list[ModelT], int]:
        """Newest first. Returns (rows, total_count)."""
        async with session_scope() as session:
            total = await session.scalar(select(func.count()).select_from(self.model))
            rows = await session.scalars(
                select(self.model).order_by(self._pk.desc()).offset(offset).limit(limit)
            )
            return list(rows), total or 0

    async def update(self, pk: Any, data: dict[str, Any]) -> ModelT | None:
        async with session_scope() as session:
            obj = await session.get(self.model, pk)
            if obj is None:
                return None
            for key, value in data.items():
                setattr(obj, key, value)
            await session.flush()
            await session.refresh(obj)  # pick up onupdate values (updated_at)
            return obj

    async def delete(self, pk: Any) -> bool:
        async with session_scope() as session:
            obj = await session.get(self.model, pk)
            if obj is None:
                return False
            await session.delete(obj)
            return True
