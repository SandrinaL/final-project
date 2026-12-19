"""
Схемы запросов и ответов. Разные классы на вход и на выход:
клиент не может передать id, user_id, status — этих полей нет во входных схемах
(лишние поля в теле молча игнорируются).
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PlainSerializer

from app.config import get_settings


def _to_local(value: datetime) -> str:
    return value.astimezone(ZoneInfo(get_settings().business_tz)).isoformat()


# Все даты в ответах отдаём в рабочем часовом поясе (по умолчанию Europe/Moscow).
LocalDateTime = Annotated[datetime, PlainSerializer(_to_local, return_type=str, when_used="json")]


class OutModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- auth ----
class TokenRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


# ---- общее ----
class Pagination(BaseModel):
    total: int
    limit: int
    offset: int
    has_more: bool


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


# ---- переговорки ----
class CreateResourceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    capacity: int = Field(ge=1, le=500)
    is_active: bool = True


class ResourceOut(OutModel):
    id: int
    name: str
    capacity: int
    is_active: bool
    created_at: LocalDateTime


class ResourceList(BaseModel):
    data: list[ResourceOut]
    pagination: Pagination


class AvailabilitySlot(BaseModel):
    starts_at: LocalDateTime
    ends_at: LocalDateTime


class AvailabilityResponse(BaseModel):
    resource_id: int
    date: date
    slots: list[AvailabilitySlot]


# ---- брони ----
class CreateBookingRequest(BaseModel):
    resource_id: int = Field(ge=1)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    comment: str | None = Field(default=None, max_length=500)


class BookingOut(OutModel):
    id: int
    resource_id: int
    user_id: int
    starts_at: LocalDateTime
    ends_at: LocalDateTime
    status: Literal["pending", "confirmed", "cancelled"]
    comment: str | None
    created_at: LocalDateTime
    calendar_data_stale: bool = False


class BookingList(BaseModel):
    data: list[BookingOut]
    pagination: Pagination


# ---- оборудование (расширение) ----
class CreateEquipmentRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class EquipmentOut(OutModel):
    id: int
    name: str
    created_at: LocalDateTime


class EquipmentList(BaseModel):
    data: list[EquipmentOut]
    pagination: Pagination


class ResourceEquipmentOut(BaseModel):
    resource_id: int
    equipment: list[EquipmentOut]
