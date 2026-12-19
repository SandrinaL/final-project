"""
Единственное место, где доменные ошибки превращаются в HTTP-ответы.
Формат тела — ErrorResponse из openapi.yaml.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.errors import (
    BookingError,
    DomainError,
    EquipmentError,
    FieldIssue,
    ForbiddenError,
    InvalidRequestError,
    NonWorkingDayError,
    NotFoundError,
    UnauthorizedError,
    ValidationFailedError,
)

log = logging.getLogger(__name__)

# Таблица «ошибка -> HTTP-код». Ищем по иерархии классов (MRO): более конкретный класс
# побеждает базовый, поэтому NonWorkingDayError (422) выигрывает у BookingError (409).
STATUS_BY_ERROR: dict[type[DomainError], int] = {
    UnauthorizedError: 401,
    ForbiddenError: 403,
    NotFoundError: 404,
    InvalidRequestError: 400,
    ValidationFailedError: 422,
    NonWorkingDayError: 422,
    BookingError: 409,
    EquipmentError: 409,
}


def status_for(exc: DomainError) -> int:
    for cls in type(exc).__mro__:
        if cls in STATUS_BY_ERROR:
            return STATUS_BY_ERROR[cls]
    return 500


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "req_unknown")


def _body(request: Request, code: str, message: str, details: list[FieldIssue] | None = None) -> dict:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": [{"field": d.field, "issue": d.issue, "message": d.message} for d in details or []],
            "request_id": _request_id(request),
        }
    }


def _issue_kind(err_type: str) -> str:
    if err_type == "missing":
        return "required"
    if err_type in {"greater_than", "greater_than_equal", "string_too_short", "too_short"}:
        return "minimum"
    if err_type in {"less_than", "less_than_equal", "string_too_long", "too_long"}:
        return "maximum"
    if err_type in {"enum", "literal_error"}:
        return "enum"
    return "format"


def _field_path(loc: tuple) -> str:
    parts = [p for p in loc[1:]]  # первый элемент — откуда параметр: body/query/path/header
    path = ""
    for part in parts:
        path += f"[{part}]" if isinstance(part, int) else (f".{part}" if path else str(part))
    return path


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    status = status_for(exc)
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(_body(request, exc.code, exc.message, exc.details), status_code=status, headers=headers)


async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        FieldIssue(_field_path(tuple(err["loc"])), _issue_kind(err["type"]), str(err["msg"]))
        for err in exc.errors()
    ]
    return JSONResponse(
        _body(request, "VALIDATION_ERROR", "Некорректные данные запроса", details), status_code=422
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if exc.status_code == 404:
        code, message = "NOT_FOUND", "Ресурс не найден"
    else:
        code, message = "INVALID_REQUEST", "Недопустимый запрос"
    return JSONResponse(_body(request, code, message), status_code=exc.status_code, headers=exc.headers)


async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    # Подробности — только в лог. Клиент не видит ни stack trace, ни SQL, ни имён таблиц.
    log.exception("unhandled error, request_id=%s", _request_id(request), exc_info=exc)
    return JSONResponse(_body(request, "INTERNAL_ERROR", "Внутренняя ошибка сервиса"), status_code=500)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error_handler)
    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_handler)
