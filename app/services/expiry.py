"""Фоновая автоотмена неподтверждённых броней."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from app.uow import UowFactory

log = logging.getLogger(__name__)


class ExpiryService:
    def __init__(self, uow_factory: UowFactory, ttl_minutes: int):
        self._uow = uow_factory
        self._ttl = timedelta(minutes=ttl_minutes)

    async def cancel_expired(self) -> int:
        async with self._uow() as uow:
            return await uow.bookings.cancel_expired_pending(self._ttl)


async def run_expiry_loop(service: ExpiryService, interval_seconds: float, stop: asyncio.Event) -> None:
    """Крутится, пока не выставлен stop. Ошибка одной итерации не убивает задачу."""
    while not stop.is_set():
        try:
            cancelled = await service.cancel_expired()
            if cancelled:
                log.info("auto-cancelled %s expired pending bookings", cancelled)
        except Exception:  # noqa: BLE001 — задача должна пережить временный сбой БД
            log.exception("expiry iteration failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass
