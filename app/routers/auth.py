from fastapi import APIRouter

from app.deps import AuthServiceDep
from app.schemas import TokenRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token", operation_id="issueToken", response_model=TokenResponse)
async def issue_token(payload: TokenRequest, service: AuthServiceDep) -> TokenResponse:
    token = await service.issue_token(payload.username, payload.password)
    return TokenResponse(access_token=token)
