import uuid
from collections.abc import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.models import User

bearer = HTTPBearer(auto_error=False)


async def get_authenticated_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError("UNAUTHORIZED", "Authentication is required", 401)
    payload = decode_access_token(credentials.credentials)
    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError as exc:
        raise AppError("TOKEN_INVALID", "Access token is invalid", 401) from exc
    user = await session.get(User, user_id)
    if user is None or not user.is_active or user.role not in {"ADMIN", "CUSTOMER"}:
        raise AppError("UNAUTHORIZED", "User is inactive or missing", 401)
    return user


def require_roles(*roles: str) -> Callable:
    async def checker(user: User = Depends(get_authenticated_user)) -> User:
        if user.role != "ADMIN" and user.role not in roles:
            raise AppError("FORBIDDEN", "Insufficient permissions", 403)
        return user

    return checker


async def require_admin(user: User = Depends(get_authenticated_user)) -> User:
    if user.role != "ADMIN":
        raise AppError("FORBIDDEN", "Admin role required", 403)
    return user

async def get_current_user(user: User = Depends(get_authenticated_user)) -> User:
    if user.role != "ADMIN":
        raise AppError("FORBIDDEN", "Customer accounts use the shop endpoints", 403)
    return user
