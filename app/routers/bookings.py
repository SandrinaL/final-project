from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Path, Query, Response

from app.config import get_settings
from app.deps import BookingServiceDep, CurrentUserDep
from app.schemas import BookingList, BookingOut, CreateBookingRequest, Pagination
from app.services.bookings import NewBooking

router = APIRouter(prefix="/bookings", tags=["bookings"])

BookingId = Annotated[int, Path(ge=1)]


def _location(booking_id: int) -> str:
    return f"{get_settings().api_prefix}/bookings/{booking_id}"


@router.get("", operation_id="listBookings", response_model=BookingList)
async def list_bookings(
    user: CurrentUserDep,
    service: BookingServiceDep,
    limit: Annotated[int, Query(ge=1)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    resource_id: int | None = None,
    status: Literal["pending", "confirmed", "cancelled"] | None = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    sort: str = "starts_at",
) -> BookingList:
    items, total, limit = await service.list(
        user,
        resource_id=resource_id,
        status=status,
        starts_from=from_,
        starts_to=to,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return BookingList(
        data=[BookingOut.model_validate(b) for b in items],
        pagination=Pagination(total=total, limit=limit, offset=offset, has_more=offset + len(items) < total),
    )


@router.post("", operation_id="createBooking", status_code=201, response_model=BookingOut)
async def create_booking(
    payload: CreateBookingRequest,
    response: Response,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    user: CurrentUserDep,
    service: BookingServiceDep,
) -> BookingOut:
    booking = await service.create(
        user,
        NewBooking(
            resource_id=payload.resource_id,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            comment=payload.comment,
        ),
        idempotency_key,
    )
    response.headers["Location"] = _location(booking.id)
    return BookingOut.model_validate(booking)


@router.get("/{booking_id}", operation_id="getBooking", response_model=BookingOut)
async def get_booking(booking_id: BookingId, user: CurrentUserDep, service: BookingServiceDep) -> BookingOut:
    return BookingOut.model_validate(await service.get(user, booking_id))


@router.post("/{booking_id}/confirm", operation_id="confirmBooking", response_model=BookingOut)
async def confirm_booking(booking_id: BookingId, user: CurrentUserDep, service: BookingServiceDep) -> BookingOut:
    return BookingOut.model_validate(await service.confirm(user, booking_id))


@router.post("/{booking_id}/cancel", operation_id="cancelBooking", response_model=BookingOut)
async def cancel_booking(booking_id: BookingId, user: CurrentUserDep, service: BookingServiceDep) -> BookingOut:
    return BookingOut.model_validate(await service.cancel(user, booking_id))
