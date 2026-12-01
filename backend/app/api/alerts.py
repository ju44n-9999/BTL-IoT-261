import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.exceptions import AppError
from app.models import Alert, User
from app.repositories.store import get_machine
from app.schemas.dto import AlertOut, Page
from app.services.audit_service import write_audit
from app.utils.pagination import page_window
from app.utils.time import utcnow

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=Page)
async def list_alerts(
    machine_id: str | None = None,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Page:
    page, page_size, offset = page_window(page, page_size)
    statement = select(Alert)
    counter = select(func.count()).select_from(Alert)
    if machine_id:
        machine = await get_machine(session, machine_id)
        if machine is None:
            return Page(items=[], total=0, page=page, page_size=page_size)
        statement = statement.where(Alert.machine_id == machine.id)
        counter = counter.where(Alert.machine_id == machine.id)
    if status:
        statement = statement.where(Alert.status == status)
        counter = counter.where(Alert.status == status)
    total = int(await session.scalar(counter) or 0)
    rows = (await session.scalars(statement.order_by(Alert.created_at.desc()).offset(offset).limit(page_size))).all()
    return Page(items=[AlertOut.model_validate(row) for row in rows], total=total, page=page, page_size=page_size)


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
async def acknowledge(
    alert_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
) -> AlertOut:
    alert = await _open(session, alert_id)
    if alert.status == "OPEN":
        alert.status = "ACKNOWLEDGED"
        alert.acknowledged_at = utcnow()
        alert.acknowledged_by = user.id
    await write_audit(
        session,
        actor_label=user.username,
        actor_user_id=user.id,
        action="ALERT_ACKNOWLEDGED",
        entity_type="alert",
        entity_id=str(alert.id),
    )
    return AlertOut.model_validate(alert)


@router.post("/{alert_id}/resolve", response_model=AlertOut)
async def resolve(
    alert_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
) -> AlertOut:
    alert = await _open(session, alert_id)
    alert.status = "RESOLVED"
    alert.resolved_at = utcnow()
    if alert.acknowledged_at is None:
        alert.acknowledged_at = alert.resolved_at
        alert.acknowledged_by = user.id
    await write_audit(
        session,
        actor_label=user.username,
        actor_user_id=user.id,
        action="ALERT_RESOLVED",
        entity_type="alert",
        entity_id=str(alert.id),
    )
    return AlertOut.model_validate(alert)


async def _open(session: AsyncSession, alert_id: uuid.UUID) -> Alert:
    alert = await session.get(Alert, alert_id)
    if alert is None:
        raise AppError("ALERT_NOT_FOUND", "Alert not found", 404)
    if alert.status == "RESOLVED":
        raise AppError("ALERT_CLOSED", "Alert is already resolved", 409)
    return alert
