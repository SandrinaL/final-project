from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Resource


class ResourceRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, resource: Resource) -> Resource:
        self.session.add(resource)
        await self.session.flush()  # flush, не commit: commit делает сценарий
        return resource

    async def get(self, resource_id: int) -> Resource | None:
        return await self.session.get(Resource, resource_id)

    async def list(self, *, is_active: bool | None, limit: int, offset: int) -> tuple[list[Resource], int]:
        conditions = []
        if is_active is not None:
            conditions.append(Resource.is_active == is_active)
        total = await self.session.scalar(select(func.count()).select_from(Resource).where(*conditions))
        rows = await self.session.scalars(
            select(Resource).where(*conditions).order_by(Resource.id).limit(limit).offset(offset)
        )
        return list(rows), total or 0
