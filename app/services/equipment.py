"""Расширение: справочник оборудования и его привязка к переговоркам."""
from __future__ import annotations

from datetime import datetime, timezone

from app.errors import EquipmentInUseError, NotFoundError, ResourceInactiveError
from app.models import Equipment, Resource
from app.services.resources import clamp_limit
from app.uow import UowFactory


class EquipmentService:
    def __init__(self, uow_factory: UowFactory):
        self._uow = uow_factory

    async def create(self, name: str) -> Equipment:
        async with self._uow() as uow:
            return await uow.equipment.add(name.strip())

    async def list(self, *, limit: int, offset: int) -> tuple[list[Equipment], int, int]:
        limit = clamp_limit(limit)
        async with self._uow() as uow:
            items, total = await uow.equipment.list(limit=limit, offset=offset)
        return items, total, limit

    async def delete(self, equipment_id: int) -> None:
        async with self._uow() as uow:
            item = await uow.equipment.get(equipment_id)
            if item is None:
                raise NotFoundError("Оборудование не найдено")
            # Конфликтующее правило: нельзя убрать оборудование, на которое рассчитаны живые брони.
            if await uow.equipment.has_active_bookings(equipment_id, datetime.now(timezone.utc)):
                raise EquipmentInUseError()
            await uow.equipment.delete(item)

    async def attach(self, resource_id: int, equipment_id: int) -> list[Equipment]:
        async with self._uow() as uow:
            resource = await uow.resources.get(resource_id)
            if resource is None:
                raise NotFoundError("Переговорка не найдена")
            if await uow.equipment.get(equipment_id) is None:
                raise NotFoundError("Оборудование не найдено")
            if not resource.is_active:
                raise ResourceInactiveError("Нельзя менять оборудование неактивной переговорки")
            await uow.equipment.attach(resource_id, equipment_id)  # повтор — не ошибка (PUT)
            return await uow.equipment.list_for_resource(resource_id)

    async def resources_with(self, equipment_id: int, *, limit: int, offset: int) -> tuple[list[Resource], int, int]:
        limit = clamp_limit(limit)
        async with self._uow() as uow:
            if await uow.equipment.get(equipment_id) is None:
                raise NotFoundError("Оборудование не найдено")
            items, total = await uow.equipment.resources_with(equipment_id, limit=limit, offset=offset)
        return items, total, limit
