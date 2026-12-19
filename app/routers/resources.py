from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path, Query, Response

from app.config import get_settings
from app.deps import AdminDep, BookingServiceDep, CurrentUserDep, ResourceServiceDep
from app.schemas import (
    AvailabilityResponse,
    AvailabilitySlot,
    CreateResourceRequest,
    Pagination,
    ResourceList,
    ResourceOut,
)

router = APIRouter(prefix="/resources", tags=["resources"])

ResourceId = Annotated[int, Path(ge=1)]


@router.get("", operation_id="listResources", response_model=ResourceList)
async def list_resources(
    _user: CurrentUserDep,
    service: ResourceServiceDep,
    limit: Annotated[int, Query(ge=1)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    is_active: bool | None = None,
) -> ResourceList:
    items, total, limit = await service.list(is_active=is_active, limit=limit, offset=offset)
    return ResourceList(
        data=[ResourceOut.model_validate(r) for r in items],
        pagination=Pagination(total=total, limit=limit, offset=offset, has_more=offset + len(items) < total),
    )


@router.post("", operation_id="createResource", status_code=201, response_model=ResourceOut)
async def create_resource(
    payload: CreateResourceRequest, response: Response, _admin: AdminDep, service: ResourceServiceDep
) -> ResourceOut:
    resource = await service.create(name=payload.name, capacity=payload.capacity, is_active=payload.is_active)
    response.headers["Location"] = f"{get_settings().api_prefix}/resources/{resource.id}"
    return ResourceOut.model_validate(resource)


@router.get("/{resource_id}", operation_id="getResource", response_model=ResourceOut)
async def get_resource(resource_id: ResourceId, _user: CurrentUserDep, service: ResourceServiceDep) -> ResourceOut:
    return ResourceOut.model_validate(await service.get(resource_id))


@router.get(
    "/{resource_id}/availability", operation_id="getResourceAvailability", response_model=AvailabilityResponse
)
async def get_availability(
    resource_id: ResourceId,
    day: Annotated[date, Query(alias="date")],
    _user: CurrentUserDep,
    service: BookingServiceDep,
) -> AvailabilityResponse:
    slots = await service.availability(resource_id, day)
    return AvailabilityResponse(
        resource_id=resource_id,
        date=day,
        slots=[AvailabilitySlot(starts_at=s, ends_at=e) for s, e in slots],
    )
