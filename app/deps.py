"""Зависимости FastAPI: текущий пользователь и сборка сервисов."""
from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings
from app.errors import ForbiddenError, UnauthorizedError
from app.security import CurrentUser, decode_token
from app.services.auth import AuthService
from app.services.bookings import BookingService
from app.services.equipment import EquipmentService
from app.services.resources import ResourceService

bearer_scheme = HTTPBearer(auto_error=False)  # ошибку формируем сами, в едином формате


def _settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> CurrentUser:
    if credentials is None:
        raise UnauthorizedError("Требуется токен доступа")
    try:
        return decode_token(credentials.credentials, secret=_settings(request).secret_key)
    except (jwt.InvalidTokenError, ValueError):
        raise UnauthorizedError("Токен недействителен или просрочен") from None


async def require_admin(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    if not user.is_admin:
        raise ForbiddenError("Операция доступна только администратору")
    return user


def get_auth_service(request: Request) -> AuthService:
    return AuthService(request.app.state.uow_factory, _settings(request))


def get_resource_service(request: Request) -> ResourceService:
    return ResourceService(request.app.state.uow_factory)


def get_booking_service(request: Request) -> BookingService:
    state = request.app.state
    return BookingService(state.uow_factory, state.calendar, state.settings)


def get_equipment_service(request: Request) -> EquipmentService:
    return EquipmentService(request.app.state.uow_factory)


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]
AdminDep = Annotated[CurrentUser, Depends(require_admin)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
ResourceServiceDep = Annotated[ResourceService, Depends(get_resource_service)]
BookingServiceDep = Annotated[BookingService, Depends(get_booking_service)]
EquipmentServiceDep = Annotated[EquipmentService, Depends(get_equipment_service)]
