"""
Бизнес-логика бронирования. Здесь нет HTTP: только доменные ошибки.

Сценарий создания брони разбит на две короткие транзакции вокруг вызова календаря:
  1) читаем: повтор по ключу? переговорка есть и активна?
  2) ходим во внешний календарь БЕЗ открытой транзакции (не держим соединение с БД,
     пока ждём чужой сервис);
  3) пишем: блокировка пользователя, лимит, пересечение, INSERT брони и ключа.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from app.config import Settings
from app.errors import (
    BookingLimitReachedError,
    FieldIssue,
    ForbiddenError,
    IdempotencyMismatchError,
    InvalidRequestError,
    InvalidStateError,
    NonWorkingDayError,
    NotFoundError,
    ResourceInactiveError,
    SlotTakenError,
    ValidationFailedError,
)
from app.models import Booking, BookingStatus
from app.security import CurrentUser
from app.services.calendar import CalendarClient
from app.services.resources import clamp_limit
from app.uow import UnitOfWork, UowFactory

MIN_DURATION = timedelta(minutes=15)
MAX_DURATION = timedelta(hours=8)
STEP_MINUTES = 15
SORT_FIELDS = ("starts_at", "created_at")


@dataclass(frozen=True)
class NewBooking:
    resource_id: int
    starts_at: datetime
    ends_at: datetime
    comment: str | None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _request_hash(data: NewBooking) -> str:
    """Отпечаток тела запроса. Один и тот же момент времени в разных поясах — одно и то же тело."""
    canonical = json.dumps(
        {
            "resource_id": data.resource_id,
            "starts_at": data.starts_at.astimezone(timezone.utc).isoformat(),
            "ends_at": data.ends_at.astimezone(timezone.utc).isoformat(),
            "comment": data.comment,
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


class BookingService:
    def __init__(self, uow_factory: UowFactory, calendar: CalendarClient, settings: Settings):
        self._uow = uow_factory
        self._calendar = calendar
        self._settings = settings
        self._tz = ZoneInfo(settings.business_tz)

    # ------------------------------------------------------------------ создание

    async def create(self, user: CurrentUser, data: NewBooking, idempotency_key: UUID) -> Booking:
        key = str(idempotency_key)
        request_hash = _request_hash(data)
        now = _utcnow()

        # Фаза 1. Только чтение.
        async with self._uow() as uow:
            replay = await self._find_replay(uow, user.id, key, request_hash)
            if replay is not None:
                return replay
            self._validate(data, now)
            resource = await uow.resources.get(data.resource_id)
            if resource is None:
                raise NotFoundError("Переговорка не найдена")
            if not resource.is_active:
                raise ResourceInactiveError()

        # Фаза 2. Внешний календарь, без открытой транзакции.
        stale = await self._check_working_days(data)

        # Фаза 3. Запись: одна транзакция.
        async with self._uow() as uow:
            # Все создания брони одного пользователя идут по очереди: иначе два параллельных
            # запроса одновременно увидят «4 брони из 5» и оба вставят пятую и шестую.
            await uow.bookings.lock_user(user.id)

            replay = await self._find_replay(uow, user.id, key, request_hash)
            if replay is not None:  # параллельный запрос с тем же ключом уже отработал
                return replay

            resource = await uow.resources.get(data.resource_id)
            if resource is None or not resource.is_active:
                raise ResourceInactiveError()

            if await uow.bookings.count_active(user.id, now) >= self._settings.max_active_bookings:
                raise BookingLimitReachedError(
                    f"Нельзя иметь больше {self._settings.max_active_bookings} активных броней"
                )

            # Проверка в коде даёт понятный ответ в обычном случае...
            if await uow.bookings.overlap_exists(data.resource_id, data.starts_at, data.ends_at):
                raise SlotTakenError()

            booking = Booking(
                resource_id=data.resource_id,
                user_id=user.id,
                starts_at=data.starts_at,
                ends_at=data.ends_at,
                status=BookingStatus.PENDING,
                comment=data.comment,
                calendar_data_stale=stale,
            )
            # ...а от гонки (в том числе между разными пользователями) защищает
            # EXCLUDE-ограничение в БД: репозиторий превратит его нарушение в SlotTakenError.
            await uow.bookings.add(booking)
            await uow.idempotency.add(
                user_id=user.id, key=key, request_hash=request_hash, booking_id=booking.id
            )
            return booking

    async def _find_replay(self, uow: UnitOfWork, user_id: int, key: str, request_hash: str) -> Booking | None:
        record = await uow.idempotency.get(user_id, key)
        if record is None:
            return None
        if record.request_hash != request_hash:
            raise IdempotencyMismatchError()
        return await uow.bookings.get(record.booking_id)

    def _validate(self, data: NewBooking, now: datetime) -> None:
        issues: list[FieldIssue] = []
        duration = data.ends_at - data.starts_at
        local_start = data.starts_at.astimezone(self._tz)

        if duration <= timedelta(0):
            issues.append(FieldIssue("ends_at", "business_rule", "Конец брони должен быть позже начала"))
        else:
            if duration < MIN_DURATION:
                issues.append(FieldIssue("ends_at", "business_rule", "Минимальная длительность брони — 15 минут"))
            if duration > MAX_DURATION:
                issues.append(FieldIssue("ends_at", "business_rule", "Длительность брони не может превышать 8 часов"))
        if local_start.minute % STEP_MINUTES != 0 or local_start.second != 0 or local_start.microsecond != 0:
            issues.append(FieldIssue("starts_at", "business_rule", "Начало брони должно быть кратно 15 минутам"))
        if data.starts_at <= now:
            issues.append(FieldIssue("starts_at", "business_rule", "Бронировать можно только будущее время"))
        if issues:
            raise ValidationFailedError(details=issues)

    async def _check_working_days(self, data: NewBooking) -> bool:
        """Проверяем и день начала, и день конца (бронь может перейти через полночь)."""
        first = data.starts_at.astimezone(self._tz).date()
        last = (data.ends_at - timedelta(microseconds=1)).astimezone(self._tz).date()
        days = sorted({first, last})
        results = await asyncio.gather(*(self._calendar.is_working_day(d) for d in days))
        for day, (working, _) in zip(days, results):
            if not working:
                raise NonWorkingDayError(
                    details=[FieldIssue("starts_at", "business_rule", f"{day.isoformat()} — нерабочий день")]
                )
        return any(stale for _, stale in results)

    # ------------------------------------------------------------------ чтение

    async def get(self, user: CurrentUser, booking_id: int) -> Booking:
        async with self._uow() as uow:
            booking = await uow.bookings.get(booking_id)
        if booking is None:
            raise NotFoundError("Бронь не найдена")
        if booking.user_id != user.id:
            raise ForbiddenError("Операция доступна только владельцу брони")
        return booking

    async def list(
        self,
        user: CurrentUser,
        *,
        resource_id: int | None,
        status: str | None,
        starts_from: datetime | None,
        starts_to: datetime | None,
        sort: str,
        limit: int,
        offset: int,
    ) -> tuple[list[Booking], int, int]:
        descending = sort.startswith("-")
        field = sort.lstrip("-")
        if field not in SORT_FIELDS:
            raise InvalidRequestError(f"Недопустимое значение параметра sort. Допустимо: {', '.join(SORT_FIELDS)}")
        for name, value in (("from", starts_from), ("to", starts_to)):
            if value is not None and value.tzinfo is None:
                raise InvalidRequestError(f"Параметр {name} должен содержать часовой пояс")
        limit = clamp_limit(limit)
        async with self._uow() as uow:
            items, total = await uow.bookings.list_for_user(
                user_id=user.id,
                resource_id=resource_id,
                status=status,
                starts_from=starts_from,
                starts_to=starts_to,
                sort_field=field,
                descending=descending,
                limit=limit,
                offset=offset,
            )
        return items, total, limit

    # ------------------------------------------------------------------ переходы статусов

    async def confirm(self, user: CurrentUser, booking_id: int) -> Booking:
        async with self._uow() as uow:
            booking = await self._get_own_for_update(uow, user, booking_id)
            if booking.status != BookingStatus.PENDING:
                raise InvalidStateError(f"Нельзя подтвердить бронь в статусе {booking.status}")
            ttl = timedelta(minutes=self._settings.pending_ttl_minutes)
            if _utcnow() >= booking.created_at + ttl:
                raise InvalidStateError("Время на подтверждение истекло")
            booking.status = BookingStatus.CONFIRMED
            return booking

    async def cancel(self, user: CurrentUser, booking_id: int) -> Booking:
        async with self._uow() as uow:
            booking = await self._get_own_for_update(uow, user, booking_id)
            if booking.status == BookingStatus.CANCELLED:
                raise InvalidStateError("Бронь уже отменена")
            booking.status = BookingStatus.CANCELLED
            return booking

    async def _get_own_for_update(self, uow: UnitOfWork, user: CurrentUser, booking_id: int) -> Booking:
        # FOR UPDATE: confirm/cancel не могут пересечься с фоновой автоотменой или друг с другом.
        booking = await uow.bookings.get(booking_id, for_update=True)
        if booking is None:
            raise NotFoundError("Бронь не найдена")
        if booking.user_id != user.id:
            raise ForbiddenError("Операция доступна только владельцу брони")
        return booking

    # ------------------------------------------------------------------ доступность

    async def availability(self, resource_id: int, day: date) -> list[tuple[datetime, datetime]]:
        day_start = datetime.combine(day, time.min, tzinfo=self._tz)
        day_end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=self._tz)
        async with self._uow() as uow:
            if await uow.resources.get(resource_id) is None:
                raise NotFoundError("Переговорка не найдена")
            busy = await uow.bookings.active_in_window(resource_id, day_start, day_end)

        slots: list[tuple[datetime, datetime]] = []
        cursor = day_start
        for booking in busy:
            start = max(booking.starts_at, day_start)
            if start > cursor:
                slots.append((cursor, start))
            cursor = max(cursor, min(booking.ends_at, day_end))
        if cursor < day_end:
            slots.append((cursor, day_end))
        return slots
