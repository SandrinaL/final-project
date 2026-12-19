from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.error_handlers import register_error_handlers
from app.middleware import RequestIdMiddleware
from app.routers import auth, bookings, equipment, health, resources
from app.services.calendar import CalendarClient
from app.services.expiry import ExpiryService, run_expiry_loop
from app.uow import UnitOfWork

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    # Один HTTP-клиент на всё приложение; тайм-ауты соединения и ответа раздельные.
    http = httpx.AsyncClient(
        base_url=settings.calendar_base_url,
        timeout=httpx.Timeout(
            connect=settings.calendar_connect_timeout,
            read=settings.calendar_read_timeout,
            write=settings.calendar_read_timeout,
            pool=settings.calendar_connect_timeout,
        ),
    )

    def uow_factory() -> UnitOfWork:
        return UnitOfWork(session_factory)

    app.state.settings = settings
    app.state.uow_factory = uow_factory
    app.state.calendar = CalendarClient(http, settings)

    stop = asyncio.Event()
    expiry_task = asyncio.create_task(
        run_expiry_loop(
            ExpiryService(uow_factory, settings.pending_ttl_minutes), settings.expiry_interval_seconds, stop
        ),
        name="pending-expiry",
    )
    try:
        yield
    finally:
        # Корректная остановка: просим задачу закончиться, ждём; если застряла — отменяем.
        stop.set()
        try:
            await asyncio.wait_for(expiry_task, timeout=5)
        except asyncio.TimeoutError:
            expiry_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await expiry_task
        await http.aclose()
        await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Meeting Room Booking API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
    for router in (health.router, auth.router, resources.router, bookings.router, equipment.router):
        app.include_router(router, prefix=settings.api_prefix)
    return app


app = create_app()
