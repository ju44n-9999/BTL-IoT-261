import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.exceptions import AppError


@lru_cache
def _dummy_password_hash() -> bytes:
    return bcrypt.hashpw(b"dummy-password-not-used", bcrypt.gensalt(rounds=4))


def _bcrypt_rounds() -> int:
    return 4 if get_settings().environment == "test" else 12


def hash_password(password: str) -> str:
    encoded = password.encode("utf-8")
    if len(encoded) > 72:
        raise AppError("PASSWORD_TOO_LONG", "Password must be at most 72 bytes", 400)
    return bcrypt.hashpw(encoded, bcrypt.gensalt(rounds=_bcrypt_rounds())).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    encoded = password.encode("utf-8")
    if len(encoded) > 72 or not password_hash:
        bcrypt.checkpw(b"dummy-password-not-used", _dummy_password_hash())
        return False
    try:
        return bcrypt.checkpw(encoded, password_hash.encode("utf-8"))
    except ValueError:
        return False


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def create_access_token(user_id: uuid.UUID, role: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "typ": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise AppError("TOKEN_EXPIRED", "Access token expired", 401) from exc
    except jwt.PyJWTError as exc:
        raise AppError("TOKEN_INVALID", "Access token is invalid", 401) from exc
    if payload.get("typ") != "access" or not payload.get("sub"):
        raise AppError("TOKEN_INVALID", "Access token is invalid", 401)
    return payload
