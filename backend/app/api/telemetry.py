from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models import Telemetry, User
from app.repositories.store import get_device_by_code, get_machine
from app.schemas.dto import Page, TelemetryIn, TelemetryOut
from app.services.gateway_service import handle_message
from app.core.exceptions import AppError
from app.utils.pagination import page_window
from app.utils.time import utcnow

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


@router.post("", response_model=TelemetryOut, status_code=201)
async def ingest(
    body: TelemetryIn,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("OPERATOR")),
) -> TelemetryOut:
    machine = await get_machine(session, body.machine_id)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    device = await get_device_by_code(session, body.device_id)
    if device is None or device.machine_id != machine.id:
        raise AppError("DEVICE_NOT_FOUND", "Device not found", 404)
    payload = {
        "schema_version": 1,
        "machine_id": machine.machine_code,
        "device_id": device.device_code,
        "telemetry_type": body.telemetry_type,
        "device_timestamp": body.device_timestamp.isoformat() if body.device_timestamp else None,
        "message_id": f"api-{uuid_hex()}",
        **{key: value for key, value in body.payload.items() if key not in {"schema_version", "machine_id", "device_id"}},
    }
    await handle_message(session, f"vendoai/v1/{machine.machine_code}/sensor/telemetry", payload)
    row = await session.scalar(
        select(Telemetry).where(Telemetry.machine_id == machine.id).order_by(Telemetry.received_at.desc()).limit(1)
    )
    if row is None:
        raise AppError("TELEMETRY_REJECTED", "Telemetry was rejected", 422)
    return TelemetryOut.model_validate(row)


@router.get("/latest", response_model=list[TelemetryOut])
async def latest(
    machine_id: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[TelemetryOut]:
    statement = select(Telemetry).order_by(Telemetry.received_at.desc()).limit(limit)
    if machine_id:
        machine = await get_machine(session, machine_id)
        if machine is None:
            return []
        statement = statement.where(Telemetry.machine_id == machine.id)
    rows = (await session.scalars(statement)).all()
    return [TelemetryOut.model_validate(row) for row in rows]


@router.get("/history", response_model=Page)
async def history(
    machine_id: str | None = None,
    telemetry_type: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Page:
    page, page_size, offset = page_window(page, page_size)
    statement = select(Telemetry)
    counter = select(func.count()).select_from(Telemetry)
    if machine_id:
        machine = await get_machine(session, machine_id)
        if machine is None:
            return Page(items=[], total=0, page=page, page_size=page_size)
        statement = statement.where(Telemetry.machine_id == machine.id)
        counter = counter.where(Telemetry.machine_id == machine.id)
    if telemetry_type:
        statement = statement.where(Telemetry.telemetry_type == telemetry_type)
        counter = counter.where(Telemetry.telemetry_type == telemetry_type)
    total = int(await session.scalar(counter) or 0)
    rows = (
        await session.scalars(statement.order_by(Telemetry.received_at.desc()).offset(offset).limit(page_size))
    ).all()
    return Page(
        items=[TelemetryOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def uuid_hex() -> str:
    import uuid

    return uuid.uuid4().hex
