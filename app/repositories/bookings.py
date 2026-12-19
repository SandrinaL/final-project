from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import exists, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import SlotTakenError
from app.models import Booking, BookingStatus

# Имя ограничения из миграции 0001. По нему отличаем «слот занят» от прочих ошибок.
OVERLAP_CONSTRAINT = "bookings_no_overlap"
_LOCK_NAMESPACE_USER_BOOKINGS = 1

SORT_COLUMNS = {"starts_at": Booking.starts_at, "created_at": Booking.created_at}


def _is_overlap_violation(exc: IntegrityError) -> bool:
    orig = exc.orig
    cause = getattr(orig, "__cause__", None)
    name = getattr(orig, "constraint_name", None) or getattr(cause, "constraint_name", None)
    return name == OVERLAP_CONSTRAINT or OVERLAP_CONSTRAINT in str(orig)


class BookingRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def lock_user(self, user_id: int) -> None:
        """Транзакционная блокировка «по пользователю»: защищает лимит броней от гонки."""
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(:ns, :uid)"),
            {"ns": _LOCK_NAMESPACE_USER_BOOKINGS, "uid": user_id},
        )

    async def get(self, booking_id: int, *, for_update: bool = False) -> Booking | None:
        stmt = select(Booking).where(Booking.id == booking_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def add(self, booking: Booking) -> Booking:
        """Вставка. Нарушение EXCLUDE-ограничения превращаем в доменную ошибку."""
        self.session.add(booking)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if _is_overlap_violation(exc):
                raise SlotTakenError() from exc
            raise
        return booking

    async def count_active(self, user_id: int, now: datetime) -> int:
        stmt = (
            select(func.count())
            .select_from(Booking)
            .where(Booking.user_id == user_id, Booking.status != BookingStatus.CANCELLED, Booking.ends_at > now)
        )
        return (await self.session.scalar(stmt)) or 0

    async def overlap_exists(self, resource_id: int, starts_at: datetime, ends_at: datetime) -> bool:
        stmt = select(
            exists().where(
                Booking.resource_id == resource_id,
                Booking.status != BookingStatus.CANCELLED,
                Booking.starts_at < ends_at,
                Booking.ends_at > starts_at,
            )
        )
        return bool(await self.session.scalar(stmt))

    async def list_for_user(
        self,
        *,
        user_id: int,
        resource_id: int | None,
        status: str | None,
        starts_from: datetime | None,
        starts_to: datetime | None,
        sort_field: str,
        descending: bool,
        limit: int,
        offset: int,
    ) -> tuple[list[Booking], int]:
        conditions = [Booking.user_id == user_id]
        if resource_id is not None:
            conditions.append(Booking.resource_id == resource_id)
        if status is not None:
            conditions.append(Booking.status == status)
        if starts_from is not None:
            conditions.append(Booking.starts_at >= starts_from)
        if starts_to is not None:
            conditions.append(Booking.starts_at < starts_to)

        column = SORT_COLUMNS[sort_field]
        order = column.desc() if descending else column.asc()
        total = await self.session.scalar(select(func.count()).select_from(Booking).where(*conditions))
        rows = await self.session.scalars(
            # id — второй ключ сортировки, чтобы страницы не «плавали» при равных значениях
            select(Booking).where(*conditions).order_by(order, Booking.id).limit(limit).offset(offset)
        )
        return list(rows), total or 0

    async def active_in_window(self, resource_id: int, start: datetime, end: datetime) -> list[Booking]:
        rows = await self.session.scalars(
            select(Booking)
            .where(
                Booking.resource_id == resource_id,
                Booking.status != BookingStatus.CANCELLED,
                Booking.starts_at < end,
                Booking.ends_at > start,
            )
            .order_by(Booking.starts_at)
        )
        return list(rows)

    async def cancel_expired_pending(self, ttl: timedelta) -> int:
        """Один атомарный UPDATE: безопасно соседствует с confirm (тот берёт FOR UPDATE)."""
        stmt = (
            update(Booking)
            .where(Booking.status == BookingStatus.PENDING, Booking.created_at <= func.now() - ttl)
            .values(status=BookingStatus.CANCELLED)
            .returning(Booking.id)
        )
        return len((await self.session.execute(stmt)).all())
