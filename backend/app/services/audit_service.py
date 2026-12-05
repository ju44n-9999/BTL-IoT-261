from app.core.logging import correlation_id
from app.models import AuditLog
from sqlalchemy.ext.asyncio import AsyncSession

_SECRET_KEYS = {"password", "password_hash", "token", "access_token", "refresh_token", "authorization", "device_token"}


async def write_audit(
    session: AsyncSession,
    *,
    actor_label: str,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    detail: dict | None = None,
    actor_user_id=None,
) -> None:
    safe_detail = None
    if detail:
        safe_detail = {key: value for key, value in detail.items() if key not in _SECRET_KEYS}
    current = correlation_id.get()
    session.add(
        AuditLog(
            actor_user_id=actor_user_id,
            actor_label=actor_label,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=safe_detail,
            correlation_id=None if current in {"", "-"} else current,
        )
    )
