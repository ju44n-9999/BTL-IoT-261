from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import create_access_token, hash_password, hash_secret, new_refresh_token, verify_password
from app.models import RefreshToken, User
from app.services.audit_service import write_audit
from app.utils.time import ensure_utc, utcnow


async def authenticate(session: AsyncSession, username: str, password: str) -> tuple[str, str, User]:
    user = await session.scalar(select(User).where(User.username == username))
    valid = user is not None and user.is_active and verify_password(password, user.password_hash if user else None)
    if not valid or user is None:
        await write_audit(
            session,
            actor_label=username,
            action="LOGIN_FAILED",
            entity_type="user",
            detail={"username": username},
        )
        await session.commit()
        raise AppError("INVALID_CREDENTIALS", "Invalid username or password", 401)
    access, refresh = await _issue_tokens(session, user)
    await write_audit(
        session,
        actor_label=user.username,
        actor_user_id=user.id,
        action="LOGIN_SUCCESS",
        entity_type="user",
        entity_id=str(user.id),
    )
    return access, refresh, user


async def rotate_refresh(session: AsyncSession, raw_token: str) -> tuple[str, str, User]:
    row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_secret(raw_token)))
    expires = ensure_utc(row.expires_at) if row else None
    if row is None or row.revoked_at is not None or expires is None or expires < utcnow():
        raise AppError("INVALID_REFRESH", "Refresh token is invalid", 401)
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AppError("INVALID_REFRESH", "Refresh token is invalid", 401)
    row.revoked_at = utcnow()
    access, refresh = await _issue_tokens(session, user)
    return access, refresh, user


async def _issue_tokens(session: AsyncSession, user: User) -> tuple[str, str]:
    settings = get_settings()
    refresh = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_secret(refresh),
            expires_at=utcnow() + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    return create_access_token(user.id, user.role), refresh


async def create_user(
    session: AsyncSession,
    *,
    username: str,
    email: str,
    password: str,
    role: str,
) -> User:
    if role not in {"ADMIN", "OPERATOR", "VIEWER"}:
        raise AppError("INVALID_ROLE", "Unknown role", 400)
    exists = await session.scalar(select(User).where((User.username == username) | (User.email == email)))
    if exists is not None:
        raise AppError("USER_EXISTS", "Username or email is already registered", 409)
    user = User(username=username, email=email, password_hash=hash_password(password), role=role, is_active=True)
    session.add(user)
    await session.flush()
    return user
