from fastapi import APIRouter

from app.schemas import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/health", operation_id="healthCheck", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse()
