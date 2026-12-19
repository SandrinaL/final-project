"""Тесты расширения «оборудование». Последний из них проверяет конфликтное правило (409)."""
from __future__ import annotations

from uuid import uuid4

import pytest

from .conftest import idem, slot

pytestmark = pytest.mark.asyncio


async def _make_equipment(admin) -> dict:
    response = await admin.post("/equipment", json={"name": f"Projector-{uuid4().hex[:8]}"})
    assert response.status_code == 201, response.text
    return response.json()


async def test_admin_creates_equipment_user_cannot(admin, alice):
    created = await admin.post("/equipment", json={"name": f"Board-{uuid4().hex[:6]}"})
    assert created.status_code == 201
    assert str(created.json()["id"]) in created.headers["Location"]

    forbidden = await alice.post("/equipment", json={"name": "Nope"})
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"


async def test_equipment_name_is_unique_ignoring_case(admin):
    name = f"VCS-{uuid4().hex[:6]}"
    assert (await admin.post("/equipment", json={"name": name})).status_code == 201

    duplicate = await admin.post("/equipment", json={"name": name.lower()})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "EQUIPMENT_NAME_TAKEN"


async def test_attach_equipment_and_find_resources_by_it(admin, alice, resource):
    equipment = await _make_equipment(admin)

    first = await admin.put(f"/resources/{resource['id']}/equipment/{equipment['id']}")
    again = await admin.put(f"/resources/{resource['id']}/equipment/{equipment['id']}")
    assert first.status_code == 200 and again.status_code == 200, "Повторная привязка — не ошибка"
    assert [e["id"] for e in again.json()["equipment"]] == [equipment["id"]]

    found = await alice.get(f"/equipment/{equipment['id']}/resources")
    assert found.status_code == 200
    assert [r["id"] for r in found.json()["data"]] == [resource["id"]]
    assert found.json()["pagination"]["total"] == 1


async def test_cannot_attach_equipment_to_inactive_resource(admin):
    inactive = (await admin.post("/resources", json={"name": f"Off-{uuid4().hex[:6]}", "capacity": 2, "is_active": False})).json()
    equipment = await _make_equipment(admin)

    response = await admin.put(f"/resources/{inactive['id']}/equipment/{equipment['id']}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "RESOURCE_INACTIVE"


async def test_unknown_equipment_is_404(admin, alice, resource):
    assert (await admin.delete("/equipment/99999999")).status_code == 404
    assert (await admin.put(f"/resources/{resource['id']}/equipment/99999999")).status_code == 404
    assert (await alice.get("/equipment/99999999/resources")).status_code == 404


async def test_cannot_delete_equipment_while_resource_has_active_booking(admin, alice, resource):
    """Конфликтное правило расширения: 409 EQUIPMENT_IN_USE, пока есть живая бронь."""
    equipment = await _make_equipment(admin)
    await admin.put(f"/resources/{resource['id']}/equipment/{equipment['id']}")
    booking = (await alice.post("/bookings", json=slot(resource["id"]), headers=idem())).json()

    blocked = await admin.delete(f"/equipment/{equipment['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "EQUIPMENT_IN_USE"

    await alice.post(f"/bookings/{booking['id']}/cancel")
    assert (await admin.delete(f"/equipment/{equipment['id']}")).status_code == 204
