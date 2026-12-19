"""
Клиент производственного календаря (isdayoff.ru или заглушка).

Правила:
  * один httpx.AsyncClient на приложение (создаётся в lifespan);
  * раздельные тайм-ауты: соединение / ответ;
  * повторы только при тайм-ауте, обрыве соединения и 5xx; пауза растёт, плюс случайная добавка;
  * на 4xx повторов нет;
  * успешные ответы кешируются, один день не запрашивается дважды (даже при параллельных запросах);
  * если календарь недоступен — запасное правило «пн–пт рабочие», результат помечается stale.
"""
from __future__ import annotations

import asyncio
import logging
import random
from datetime import date

import httpx

from app.config import Settings

log = logging.getLogger(__name__)


class CalendarUnavailable(Exception):
    pass


class CalendarClient:
    def __init__(self, http: httpx.AsyncClient, settings: Settings):
        self._http = http
        self._attempts = settings.calendar_max_attempts
        self._backoff = settings.calendar_backoff_base
        self._cache: dict[date, bool] = {}
        self._locks: dict[date, asyncio.Lock] = {}

    async def is_working_day(self, day: date) -> tuple[bool, bool]:
        """Возвращает (рабочий_ли_день, данные_приблизительные)."""
        if day in self._cache:
            return self._cache[day], False
        lock = self._locks.setdefault(day, asyncio.Lock())
        async with lock:  # single-flight: пять параллельных запросов -> один поход в календарь
            if day in self._cache:
                return self._cache[day], False
            try:
                value = await self._fetch(day)
            except CalendarUnavailable:
                log.warning("calendar unavailable for %s, using weekday fallback", day)
                return day.weekday() < 5, True  # запасной вариант НЕ кешируем
            self._cache[day] = value
            return value, False

    async def _fetch(self, day: date) -> bool:
        path = f"/{day:%Y%m%d}"
        for attempt in range(self._attempts):
            try:
                response = await self._http.get(path)
            except httpx.TransportError as exc:  # тайм-ауты и обрывы соединения
                log.info("calendar attempt %s failed: %r", attempt + 1, exc)
            else:
                if response.status_code >= 500:
                    log.info("calendar attempt %s got %s", attempt + 1, response.status_code)
                elif response.status_code >= 400:
                    raise CalendarUnavailable(f"client error {response.status_code}")  # без повторов
                else:
                    text = response.text.strip()
                    if text in ("0", "1"):
                        return text == "0"
                    raise CalendarUnavailable(f"unexpected answer {text!r}")  # без повторов
            if attempt < self._attempts - 1:
                await asyncio.sleep(self._backoff * 2**attempt + random.uniform(0, self._backoff))
        raise CalendarUnavailable("retries exhausted")
