"""
Unit of Work: одна транзакция на один сценарий.

    async with uow_factory() as uow:
        ... работаем с uow.bookings, uow.resources ...
    # выход без исключения -> commit, с исключением -> rollback

Репозитории сами НЕ делают commit: границу транзакции задаёт сервис.
"""
from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.bookings import BookingRepository
from app.repositories.equipment import EquipmentRepository
from app.repositories.idempotency import IdempotencyRepository
from app.repositories.resources import ResourceRepository
from app.repositories.users import UserRepository


class UnitOfWork:
    session: AsyncSession

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._session_factory = session_factory

    async def __aenter__(self) -> "UnitOfWork":
        self.session = self._session_factory()
        self.users = UserRepository(self.session)
        self.resources = ResourceRepository(self.session)
        self.bookings = BookingRepository(self.session)
        self.idempotency = IdempotencyRepository(self.session)
        self.equipment = EquipmentRepository(self.session)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                await self.session.commit()
            else:
                await self.session.rollback()
        finally:
            await self.session.close()


UowFactory = Callable[[], UnitOfWork]
