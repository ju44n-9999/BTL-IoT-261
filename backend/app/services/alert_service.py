from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Alert, Machine
from app.services.events import emit
from app.services.outbox_service import enqueue_sync
from app.utils.time import utcnow


async def ensure_alert(
    session: AsyncSession,
    *,
    machine: Machine,
    slot_id,
    alert_type: str,
    severity: str,
    message: str,
    dedupe_key: str,
    source: str,
    cooldown_seconds: int | None = None,
) -> Alert | None:
    existing = await session.scalar(
        select(Alert).where(Alert.dedupe_key == dedupe_key, Alert.status != "RESOLVED")
    )
    if existing is not None:
        return existing
    if cooldown_seconds:
        cutoff = utcnow() - timedelta(seconds=cooldown_seconds)
        recent = await session.scalar(
            select(Alert)
            .where(Alert.dedupe_key == dedupe_key)
            .order_by(Alert.created_at.desc())
            .limit(1)
        )
        if recent is not None:
            created = recent.created_at
            if created.tzinfo is None:
                from datetime import timezone

                created = created.replace(tzinfo=timezone.utc)
            if created >= cutoff:
                return recent
    alert = Alert(
        machine_id=machine.id,
        slot_id=slot_id,
        alert_type=alert_type,
        severity=severity,
        message=message[:500],
        status="OPEN",
        source=source,
        dedupe_key=dedupe_key,
    )
    try:
        async with session.begin_nested():
            session.add(alert)
            await session.flush()
    except IntegrityError:
        return await session.scalar(
            select(Alert).where(Alert.dedupe_key == dedupe_key, Alert.status != "RESOLVED")
        )
    emit(
        machine.machine_code,
        "alert.created",
        {
            "alert_id": str(alert.id),
            "alert_type": alert.alert_type,
            "severity": alert.severity,
            "message": alert.message,
            "source": alert.source,
        },
    )
    await enqueue_sync(
        session,
        aggregate_type="alert",
        aggregate_id=str(alert.id),
        machine_code=machine.machine_code,
        kind="telemetry",
        data={
            "alert_type": alert.alert_type,
            "alert_severity": alert.severity,
            "alert_message": alert.message,
            "alert_source": alert.source,
        },
    )
    return alert


def cooldown() -> int:
    return get_settings().alert_cooldown_seconds
