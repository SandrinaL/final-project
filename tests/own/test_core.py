"""Собственные тесты ядра: то, что приёмочные не проверяют."""
from __future__ import annotations

import asyncio
from datetime import datetime

import pytest

from .conftest import idem, next_working_day, slot

pytestmark = pytest.mark.asyncio


async def test_wrong_password_gives_401_in_error_format(anon):
    response = await anon.post("/auth/token", json={"username": "alice", "password": "wrong"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


async def test_race_between_two_users_is_stopped_by_database(alice, bob, resource):
    """
    Алиса и Боб одновременно бронируют один слот. Блокировка «по пользователю» их НЕ сериализует
    (она своя у каждого), поэтому гонку здесь решает только EXCLUDE-ограничение в базе.
    """
    payload = slot(resource["id"])
    results = await asyncio.gather(
        *[client.post("/bookings", json=payload, headers=idem()) for client in (alice, bob) for _ in range(4)]
    )
    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 1, codes
    assert codes.count(409) == 7, codes
    assert all(r.json()["error"]["code"] == "SLOT_TAKEN" for r in results if r.status_code == 409)


async def test_parallel_requests_cannot_exceed_booking_limit(alice, resource):
    """Семь параллельных запросов на разное время: активных броней должно стать ровно пять."""
    results = await asyncio.gather(
        *[alice.post("/bookings", json=slot(resource["id"], hour=8 + i), headers=idem()) for i in range(7)]
    )
    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 5, codes
    assert all(r.json()["error"]["code"] == "BOOKING_LIMIT_REACHED" for r in results if r.status_code == 409)


async def test_other_user_cannot_read_or_confirm_my_booking(alice, bob, resource):
    created = await alice.post("/bookings", json=slot(resource["id"]), headers=idem())
    booking_id = created.json()["id"]

    assert (await bob.get(f"/bookings/{booking_id}")).status_code == 403
    assert (await bob.post(f"/bookings/{booking_id}/confirm")).status_code == 403
    listing = await bob.get("/bookings", params={"resource_id": resource["id"]})
    assert listing.json()["pagination"]["total"] == 0, "Боб не должен видеть чужие брони в списке"


async def test_confirmed_booking_can_be_cancelled_but_not_confirmed_twice(alice, resource):
    booking_id = (await alice.post("/bookings", json=slot(resource["id"]), headers=idem())).json()["id"]

    assert (await alice.post(f"/bookings/{booking_id}/confirm")).status_code == 200
    again = await alice.post(f"/bookings/{booking_id}/confirm")
    assert again.status_code == 409 and again.json()["error"]["code"] == "INVALID_STATE"
    assert (await alice.post(f"/bookings/{booking_id}/cancel")).json()["status"] == "cancelled"


async def test_limit_is_capped_at_100(alice):
    response = await alice.get("/bookings", params={"limit": 1000})
    assert response.status_code == 200
    assert response.json()["pagination"]["limit"] == 100


async def test_sort_descending_by_starts_at(alice, resource):
    for hour in (9, 12, 15):
        await alice.post("/bookings", json=slot(resource["id"], hour=hour), headers=idem())
    response = await alice.get("/bookings", params={"resource_id": resource["id"], "sort": "-starts_at"})
    starts = [b["starts_at"] for b in response.json()["data"]]
    assert starts == sorted(starts, reverse=True) and len(starts) == 3


async def test_booking_without_timezone_is_validation_error(alice, resource):
    payload = slot(resource["id"])
    payload["starts_at"] = payload["starts_at"][:19]  # без смещения
    response = await alice.post("/bookings", json=payload, headers=idem())
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "starts_at"


async def test_availability_returns_free_gaps(alice, resource):
    day = next_working_day()
    created = (await alice.post("/bookings", json=slot(resource["id"], hour=10, minutes=60, day=day), headers=idem())).json()
    response = await alice.get(f"/resources/{resource['id']}/availability", params={"date": day.isoformat()})
    slots = response.json()["slots"]

    assert len(slots) == 2, "Один занятый час делит сутки на два свободных промежутка"
    # первый промежуток заканчивается там, где начинается бронь; второй начинается там, где она кончается
    assert datetime.fromisoformat(slots[0]["ends_at"]) == datetime.fromisoformat(created["starts_at"])
    assert datetime.fromisoformat(slots[1]["starts_at"]) == datetime.fromisoformat(created["ends_at"])
