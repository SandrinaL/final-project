"""
Доменные ошибки. Они ничего не знают про HTTP.
В коды ответов их переводит один модуль: error_handlers.py.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldIssue:
    field: str
    issue: str
    message: str


class DomainError(Exception):
    code = "INTERNAL_ERROR"
    default_message = "Внутренняя ошибка сервиса"

    def __init__(self, message: str | None = None, details: list[FieldIssue] | None = None):
        self.message = message or self.default_message
        self.details = list(details or [])
        super().__init__(self.message)


class NotFoundError(DomainError):
    code = "NOT_FOUND"
    default_message = "Объект не найден"


class UnauthorizedError(DomainError):
    code = "UNAUTHORIZED"
    default_message = "Требуется аутентификация"


class ForbiddenError(DomainError):
    code = "FORBIDDEN"
    default_message = "Недостаточно прав"


class InvalidRequestError(DomainError):
    code = "INVALID_REQUEST"
    default_message = "Недопустимый запрос"


class ValidationFailedError(DomainError):
    code = "VALIDATION_ERROR"
    default_message = "Некорректные данные запроса"


# ---- Ошибки бронирования: общий базовый класс BookingError ----


class BookingError(DomainError):
    """Базовый класс для всех ошибок правил бронирования."""


class SlotTakenError(BookingError):
    code = "SLOT_TAKEN"
    default_message = "Это время уже занято"


class BookingLimitReachedError(BookingError):
    code = "BOOKING_LIMIT_REACHED"
    default_message = "Достигнут лимит активных броней"


class ResourceInactiveError(BookingError):
    code = "RESOURCE_INACTIVE"
    default_message = "Переговорка неактивна"


class NonWorkingDayError(BookingError):
    code = "NON_WORKING_DAY"
    default_message = "Бронирование возможно только в рабочие дни"


class IdempotencyMismatchError(BookingError):
    code = "IDEMPOTENCY_MISMATCH"
    default_message = "Этот Idempotency-Key уже использован с другим запросом"


class InvalidStateError(BookingError):
    code = "INVALID_STATE"
    default_message = "Операция невозможна в текущем статусе брони"


class BookingPolicyConflictError(BookingError):
    pass


# ---- Ошибки расширения «оборудование» ----


class EquipmentError(DomainError):
    """Базовый класс для конфликтов в справочнике оборудования."""


class EquipmentNameTakenError(EquipmentError):
    code = "EQUIPMENT_NAME_TAKEN"
    default_message = "Оборудование с таким названием уже существует"


class EquipmentInUseError(EquipmentError):
    code = "EQUIPMENT_IN_USE"
    default_message = "Оборудование привязано к переговорке с активными бронями"
