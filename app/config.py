"""Все настройки сервиса. Читаются из переменных окружения (и из .env)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Обязательные: без них сервис не стартует (так мы не забудем их задать).
    database_url: str
    secret_key: str
    calendar_base_url: str

    api_prefix: str = "/api/v1"
    business_tz: str = "Europe/Moscow"  # в каком поясе считаем «рабочий день» и «сутки»
    token_ttl_minutes: int = 60

    # Бизнес-правила
    pending_ttl_minutes: int = 15
    expiry_interval_seconds: int = 30
    max_active_bookings: int = 5

    # Внешний календарь: тайм-ауты и повторы
    calendar_connect_timeout: float = 1.0
    calendar_read_timeout: float = 2.0
    calendar_max_attempts: int = 3
    calendar_backoff_base: float = 0.2


@lru_cache
def get_settings() -> Settings:
    return Settings()
