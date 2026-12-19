from __future__ import annotations

import asyncio

from app.config import Settings
from app.errors import UnauthorizedError
from app.security import DUMMY_HASH, create_token, verify_password
from app.uow import UowFactory


class AuthService:
    def __init__(self, uow_factory: UowFactory, settings: Settings):
        self._uow = uow_factory
        self._settings = settings

    async def issue_token(self, username: str, password: str) -> str:
        async with self._uow() as uow:
            user = await uow.users.get_by_username(username)
        # PBKDF2 — тяжёлая CPU-операция: выносим в поток, чтобы не блокировать event loop.
        stored = user.password_hash if user else DUMMY_HASH
        ok = await asyncio.to_thread(verify_password, password, stored)
        if user is None or not ok:
            raise UnauthorizedError("Неверный логин или пароль")
        return create_token(
            user.id, user.role, secret=self._settings.secret_key, ttl_minutes=self._settings.token_ttl_minutes
        )
