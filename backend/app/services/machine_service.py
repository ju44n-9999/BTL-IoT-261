from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models import Alert, Device, Machine, Slot
from app.repositories.store import get_machine
from app.services.audit_service import write_audit
from app.services.events import emit
from app.utils.pagination import page_window
from app.utils.time import ensure_utc, utcnow


async def list_machines(session: AsyncSession, page: int, page_size: int, status: str | None) -> tuple[list[Machine], int]:
    page, page_size, offset = page_window(page, page_size)
    statement = select(Machine)
    counter = select(func.count()).select_from(Machine)
    if status:
        statement = statement.where(Machine.status == status)
        counter = counter.where(Machine.status == status)
    total = int(await session.scalar(counter) or 0)
    rows = (await session.scalars(statement.order_by(Machine.machine_code).offset(offset).limit(page_size))).all()
    return list(rows), total


async def create_machine(session: AsyncSession, data: dict, actor: str, actor_user_id=None) -> Machine:
    existing = await get_machine(session, data["machine_code"])
    if existing is not None:
        raise AppError("MACHINE_EXISTS", "Machine code already exists", 409)
    machine = Machine(
        machine_code=data["machine_code"],
        name=data["name"],
        location_label=data.get("location_label") or "",
        status=data.get("status") or "OFFLINE",
        maintenance_mode=bool(data.get("maintenance_mode", False)),
        firmware_version=data.get("firmware_version"),
    )
    if machine.status == "MAINTENANCE":
        machine.maintenance_mode = True
    session.add(machine)
    await session.flush()
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="MACHINE_CREATED",
        entity_type="machine",
        entity_id=str(machine.id),
        detail={"machine_code": machine.machine_code},
    )
    return machine


async def update_machine(session: AsyncSession, ref: str, changes: dict, actor: str, actor_user_id=None) -> Machine:
    machine = await get_machine(session, ref)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    previous = machine.status
    for field in ("name", "location_label", "status", "firmware_version", "maintenance_mode"):
        if field in changes and changes[field] is not None:
            setattr(machine, field, changes[field])
    if machine.status == "MAINTENANCE":
        machine.maintenance_mode = True
    if machine.status == "ONLINE":
        machine.maintenance_mode = False
    machine.updated_at = utcnow()
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="MACHINE_UPDATED",
        entity_type="machine",
        entity_id=str(machine.id),
        detail={"status": machine.status},
    )
    if previous != machine.status:
        emit(machine.machine_code, "machine.status_changed", {"status": machine.status, "previous": previous})
    return machine


async def machine_status(session: AsyncSession, ref: str) -> dict:
    machine = await get_machine(session, ref)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    devices = (await session.scalars(select(Device).where(Device.machine_id == machine.id))).all()
    open_alerts = int(
        await session.scalar(
            select(func.count()).select_from(Alert).where(Alert.machine_id == machine.id, Alert.status != "RESOLVED")
        )
        or 0
    )
    low_slots = (await session.scalars(select(Slot).where(Slot.machine_id == machine.id, Slot.is_enabled.is_(True)))).all()
    low = sum(1 for slot in low_slots if slot.current_stock < slot.low_stock_threshold)
    now = utcnow()
    device_rows = []
    for device in devices:
        seen = ensure_utc(device.last_seen_at)
        device_rows.append(
            {
                "id": device.id,
                "machine_id": device.machine_id,
                "device_code": device.device_code,
                "device_type": device.device_type,
                "connection_type": device.connection_type,
                "firmware_version": device.firmware_version,
                "status": device.status,
                "last_seen_at": device.last_seen_at,
                "heartbeat_age_seconds": None if seen is None else (now - seen).total_seconds(),
            }
        )
    return {
        "machine": machine,
        "devices": device_rows,
        "open_alerts": open_alerts,
        "slots_low_stock": low,
    }


async def list_devices(session: AsyncSession, ref: str) -> list[Device]:
    machine = await get_machine(session, ref)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    rows = (await session.scalars(select(Device).where(Device.machine_id == machine.id).order_by(Device.device_code))).all()
    return list(rows)


async def add_device(session: AsyncSession, ref: str, data: dict, token_hash: str | None) -> Device:
    machine = await get_machine(session, ref)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    existing = await session.scalar(select(Device).where(Device.device_code == data["device_code"]))
    if existing is not None:
        raise AppError("DEVICE_EXISTS", "Device code already exists", 409)
    device = Device(
        machine_id=machine.id,
        device_code=data["device_code"],
        device_type=data["device_type"],
        connection_type=data.get("connection_type") or "MQTT",
        firmware_version=data.get("firmware_version"),
        auth_token_hash=token_hash,
        status="OFFLINE",
    )
    session.add(device)
    await session.flush()
    return device
