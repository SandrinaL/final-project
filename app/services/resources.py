from __future__ import annotations

from app.errors import NotFoundError
from app.models import Resource
from app.uow import UowFactory

MAX_LIMIT = 100


def clamp_limit(limit: int) -> int:
    """limit больше максимума приводится к максимуму (требование контракта)."""
    return min(limit, MAX_LIMIT)


class ResourceService:
    def __init__(self, uow_factory: UowFactory):
        self._uow = uow_factory

    async def create(self, *, name: str, capacity: int, is_active: bool) -> Resource:
        async with self._uow() as uow:
            return await uow.resources.add(Resource(name=name, capacity=capacity, is_active=is_active))

    async def get(self, resource_id: int) -> Resource:
        async with self._uow() as uow:
            resource = await uow.resources.get(resource_id)
        if resource is None:
            raise NotFoundError("Переговорка не найдена")
        return resource

    async def list(self, *, is_active: bool | None, limit: int, offset: int) -> tuple[list[Resource], int, int]:
        limit = clamp_limit(limit)
        async with self._uow() as uow:
            items, total = await uow.resources.list(is_active=is_active, limit=limit, offset=offset)
        return items, total, limit
