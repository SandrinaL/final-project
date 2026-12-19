from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import IdempotencyKey


class IdempotencyRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, user_id: int, key: str) -> IdempotencyKey | None:
        stmt = select(IdempotencyKey).where(IdempotencyKey.user_id == user_id, IdempotencyKey.key == key)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def add(self, *, user_id: int, key: str, request_hash: str, booking_id: int) -> None:
        self.session.add(
            IdempotencyKey(user_id=user_id, key=key, request_hash=request_hash, booking_id=booking_id)
        )
        await self.session.flush()
