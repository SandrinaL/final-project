from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import EquipmentNameTakenError
from app.models import Booking, BookingStatus, Equipment, Resource, ResourceEquipment


class EquipmentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, name: str) -> Equipment:
        item = Equipment(name=name)
        self.session.add(item)
        try:
            await self.session.flush()
        except IntegrityError as exc:  # уникальный индекс по lower(name)
            raise EquipmentNameTakenError() from exc
        return item

    async def get(self, equipment_id: int) -> Equipment | None:
        return await self.session.get(Equipment, equipment_id)

    async def list(self, *, limit: int, offset: int) -> tuple[list[Equipment], int]:
        total = await self.session.scalar(select(func.count()).select_from(Equipment))
        rows = await self.session.scalars(select(Equipment).order_by(Equipment.id).limit(limit).offset(offset))
        return list(rows), total or 0

    async def delete(self, equipment: Equipment) -> None:
        await self.session.execute(delete(Equipment).where(Equipment.id == equipment.id))

    async def attach(self, resource_id: int, equipment_id: int) -> None:
        stmt = (
            pg_insert(ResourceEquipment)
            .values(resource_id=resource_id, equipment_id=equipment_id)
            .on_conflict_do_nothing()
        )
        await self.session.execute(stmt)

    async def list_for_resource(self, resource_id: int) -> list[Equipment]:
        rows = await self.session.scalars(
            select(Equipment)
            .join(ResourceEquipment, ResourceEquipment.equipment_id == Equipment.id)
            .where(ResourceEquipment.resource_id == resource_id)
            .order_by(Equipment.id)
        )
        return list(rows)

    async def has_active_bookings(self, equipment_id: int, now: datetime) -> bool:
        """Есть ли у переговорок с этим оборудованием незавершённые активные брони."""
        inner = (
            select(Booking.id)
            .join(ResourceEquipment, ResourceEquipment.resource_id == Booking.resource_id)
            .where(
                ResourceEquipment.equipment_id == equipment_id,
                Booking.status != BookingStatus.CANCELLED,
                Booking.ends_at > now,
            )
        )
        return bool(await self.session.scalar(select(exists(inner))))

    async def resources_with(self, equipment_id: int, *, limit: int, offset: int) -> tuple[list[Resource], int]:
        base = (
            select(Resource)
            .join(ResourceEquipment, ResourceEquipment.resource_id == Resource.id)
            .where(ResourceEquipment.equipment_id == equipment_id)
        )
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))
        rows = await self.session.scalars(base.order_by(Resource.id).limit(limit).offset(offset))
        return list(rows), total or 0
