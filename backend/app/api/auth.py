from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authenticated_user as get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import login_limiter
from app.models import User
from app.schemas.dto import LoginRequest, RefreshRequest, TokenResponse, UserOut
from app.services.auth_service import authenticate, rotate_refresh

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_key(request: Request, username: str) -> str:
    host = request.client.host if request.client else "unknown"
    return f"{host}:{username}"


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request, session: AsyncSession = Depends(get_db)) -> TokenResponse:
    settings = get_settings()
    login_limiter.check(_client_key(request, body.username), settings.login_rate_limit, settings.login_rate_window_seconds)
    access, refresh, _user = await authenticate(session, body.username, body.password)
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, session: AsyncSession = Depends(get_db)) -> TokenResponse:
    settings = get_settings()
    access, new_refresh, _user = await rotate_refresh(session, body.refresh_token)
    return TokenResponse(
        access_token=access,
        refresh_token=new_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user
