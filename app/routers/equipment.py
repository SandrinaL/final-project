"""Расширение контракта: оборудование переговорок."""
from typing import Annotated

from fastapi import APIRouter, Path, Query, Response

from app.config import get_settings
from app.deps import AdminDep, CurrentUserDep, EquipmentServiceDep
from app.schemas import (
    CreateEquipmentRequest,
    EquipmentList,
    EquipmentOut,
    Pagination,
    ResourceEquipmentOut,
    ResourceList,
    ResourceOut,
)

router = APIRouter(tags=["equipment"])

Id = Annotated[int, Path(ge=1)]


@router.get("/equipment", operation_id="listEquipment", response_model=EquipmentList)
async def list_equipment(
    _user: CurrentUserDep,
    service: EquipmentServiceDep,
    limit: Annotated[int, Query(ge=1)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> EquipmentList:
    items, total, limit = await service.list(limit=limit, offset=offset)
    return EquipmentList(
        data=[EquipmentOut.model_validate(i) for i in items],
        pagination=Pagination(total=total, limit=limit, offset=offset, has_more=offset + len(items) < total),
    )


@router.post("/equipment", operation_id="createEquipment", status_code=201, response_model=EquipmentOut)
async def create_equipment(
    payload: CreateEquipmentRequest, response: Response, _admin: AdminDep, service: EquipmentServiceDep
) -> EquipmentOut:
    item = await service.create(payload.name)
    response.headers["Location"] = f"{get_settings().api_prefix}/equipment/{item.id}"
    return EquipmentOut.model_validate(item)


@router.delete("/equipment/{equipment_id}", operation_id="deleteEquipment", status_code=204)
async def delete_equipment(equipment_id: Id, _admin: AdminDep, service: EquipmentServiceDep) -> Response:
    await service.delete(equipment_id)
    return Response(status_code=204)


@router.get(
    "/equipment/{equipment_id}/resources", operation_id="listResourcesWithEquipment", response_model=ResourceList
)
async def list_resources_with_equipment(
    equipment_id: Id,
    _user: CurrentUserDep,
    service: EquipmentServiceDep,
    limit: Annotated[int, Query(ge=1)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ResourceList:
    items, total, limit = await service.resources_with(equipment_id, limit=limit, offset=offset)
    return ResourceList(
        data=[ResourceOut.model_validate(r) for r in items],
        pagination=Pagination(total=total, limit=limit, offset=offset, has_more=offset + len(items) < total),
    )


@router.put(
    "/resources/{resource_id}/equipment/{equipment_id}",
    operation_id="attachEquipment",
    response_model=ResourceEquipmentOut,
)
async def attach_equipment(
    resource_id: Id, equipment_id: Id, _admin: AdminDep, service: EquipmentServiceDep
) -> ResourceEquipmentOut:
    items = await service.attach(resource_id, equipment_id)
    return ResourceEquipmentOut(resource_id=resource_id, equipment=[EquipmentOut.model_validate(i) for i in items])
