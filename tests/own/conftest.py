"""Фикстуры собственных тестов. Как и приёмочные, работают с сервисом только по HTTP."""
from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import httpx
import pytest_asyncio

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000/api/v1")
PASSWORDS = {"alice": "alice-secret", "bob": "bob-secret", "admin": "admin-secret"}
MSK = timezone(timedelta(hours=3))


def next_working_day(offset_days: int = 7) -> date:
    day = datetime.now(MSK).date() + timedelta(days=offset_days)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def slot(resource_id: int, hour: int = 10, minutes: int = 60, day: date | None = None) -> dict:
    starts = datetime.combine(day or next_working_day(), time(hour, 0), tzinfo=MSK)
    return {
        "resource_id": resource_id,
        "starts_at": starts.isoformat(),
        "ends_at": (starts + timedelta(minutes=minutes)).isoformat(),
    }


def idem() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid4())}


async def _login(username: str) -> httpx.AsyncClient:
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=20.0) as anon:
        response = await anon.post("/auth/token", json={"username": username, "password": PASSWORDS[username]})
        response.raise_for_status()
        token = response.json()["access_token"]
    return httpx.AsyncClient(base_url=BASE_URL, timeout=20.0, headers={"Authorization": f"Bearer {token}"})


async def _cancel_all_active(client: httpx.AsyncClient) -> None:
    """Уборка: отменяем всё активное, чтобы тесты не упирались в лимит 5 броней."""
    for status in ("pending", "confirmed"):
        page = await client.get("/bookings", params={"status": status, "limit": 100})
        for booking in page.json()["data"]:
            await client.post(f"/bookings/{booking['id']}/cancel")


@pytest_asyncio.fixture
async def anon():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=20.0) as client:
        yield client


@pytest_asyncio.fixture
async def alice():
    client = await _login("alice")
    try:
        yield client
    finally:
        await _cancel_all_active(client)
        await client.aclose()


@pytest_asyncio.fixture
async def bob():
    client = await _login("bob")
    try:
        yield client
    finally:
        await _cancel_all_active(client)
        await client.aclose()


@pytest_asyncio.fixture
async def admin():
    client = await _login("admin")
    try:
        yield client
    finally:
        await client.aclose()


@pytest_asyncio.fixture
async def resource(admin):
    response = await admin.post("/resources", json={"name": f"Room-{uuid4().hex[:8]}", "capacity": 6})
    assert response.status_code == 201, response.text
    return response.json()
