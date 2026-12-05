import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models import Machine, Product, Slot
from app.repositories.store import get_machine
from app.services.alert_service import cooldown, ensure_alert
from app.services.audit_service import write_audit
from app.services.events import emit
from app.services.outbox_service import enqueue_sync
from app.utils.time import utcnow


async def list_slots(session: AsyncSession, machine_ref: str) -> tuple[Machine, list[Slot]]:
    machine = await get_machine(session, machine_ref)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    rows = (
        await session.scalars(select(Slot).where(Slot.machine_id == machine.id).order_by(Slot.slot_code))
    ).all()
    return machine, list(rows)


async def create_slot(session: AsyncSession, machine_ref: str, data: dict) -> Slot:
    machine = await get_machine(session, machine_ref)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    if data["current_stock"] > data["capacity"]:
        raise AppError("INVALID_STOCK", "Stock cannot exceed capacity", 400)
    if data.get("product_id"):
        product = await session.get(Product, data["product_id"])
        if product is None:
            raise AppError("PRODUCT_NOT_FOUND", "Product not found", 404)
    slot = Slot(
        machine_id=machine.id,
        slot_code=data["slot_code"],
        product_id=data.get("product_id"),
        capacity=data["capacity"],
        current_stock=data["current_stock"],
        low_stock_threshold=data["low_stock_threshold"],
        is_enabled=data.get("is_enabled", True),
        locked=False,
    )
    session.add(slot)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise AppError("SLOT_EXISTS", "Slot code already exists on this machine", 409) from exc
    return slot


async def update_slot(session: AsyncSession, slot_id: uuid.UUID, changes: dict, actor: str, actor_user_id=None) -> Slot:
    slot = await session.get(Slot, slot_id)
    if slot is None:
        raise AppError("SLOT_NOT_FOUND", "Slot not found", 404)
    if "product_id" in changes:
        if changes["product_id"] is not None:
            product = await session.get(Product, changes["product_id"])
            if product is None:
                raise AppError("PRODUCT_NOT_FOUND", "Product not found", 404)
        slot.product_id = changes["product_id"]
    for field in ("capacity", "low_stock_threshold", "is_enabled", "locked", "current_stock"):
        if field in changes and changes[field] is not None:
            setattr(slot, field, changes[field])
    if slot.current_stock > slot.capacity or slot.current_stock < 0 or slot.capacity <= 0:
        raise AppError("INVALID_STOCK", "Stock must be within capacity", 400)
    slot.updated_at = utcnow()
    machine = await session.get(Machine, slot.machine_id)
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="SLOT_UPDATED",
        entity_type="slot",
        entity_id=str(slot.id),
        detail={"slot_code": slot.slot_code, "current_stock": slot.current_stock, "locked": slot.locked},
    )
    if machine is not None:
        emit(machine.machine_code, "inventory.updated", {"slot_code": slot.slot_code, "current_stock": slot.current_stock})
    return slot


async def restock(session: AsyncSession, slot_id: uuid.UUID, quantity: int, actor: str, actor_user_id=None) -> Slot:
    if quantity <= 0:
        raise AppError("INVALID_STOCK", "Restock quantity must be positive", 400)
    slot = await session.get(Slot, slot_id)
    if slot is None:
        raise AppError("SLOT_NOT_FOUND", "Slot not found", 404)
    updated = slot.current_stock + quantity
    if updated > slot.capacity:
        raise AppError("INVALID_STOCK", "Restock would exceed slot capacity", 400)
    slot.current_stock = updated
    slot.updated_at = utcnow()
    machine = await session.get(Machine, slot.machine_id)
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="SLOT_RESTOCKED",
        entity_type="slot",
        entity_id=str(slot.id),
        detail={"quantity": quantity, "current_stock": slot.current_stock},
    )
    if machine is not None:
        emit(machine.machine_code, "inventory.updated", {"slot_code": slot.slot_code, "current_stock": slot.current_stock})
        await enqueue_sync(
            session,
            aggregate_type="inventory",
            aggregate_id=str(slot.id),
            machine_code=machine.machine_code,
            kind="attributes",
            data={f"stock_{slot.slot_code}": slot.current_stock},
        )
    return slot


async def low_stock(session: AsyncSession, machine_ref: str | None) -> list[tuple[Slot, Machine]]:
    statement = select(Slot, Machine).join(Machine, Machine.id == Slot.machine_id).where(Slot.is_enabled.is_(True))
    if machine_ref:
        machine = await get_machine(session, machine_ref)
        if machine is None:
            return []
        statement = statement.where(Slot.machine_id == machine.id)
    rows = (await session.execute(statement.order_by(Machine.machine_code, Slot.slot_code))).all()
    return [(slot, machine) for slot, machine in rows if slot.current_stock < slot.low_stock_threshold]


async def raise_low_stock_if_needed(session: AsyncSession, slot: Slot, machine: Machine) -> None:
    if slot.current_stock < slot.low_stock_threshold:
        await ensure_alert(
            session,
            machine=machine,
            slot_id=slot.id,
            alert_type="LOW_STOCK",
            severity="WARNING",
            message=f"Slot {slot.slot_code} has {slot.current_stock} remaining, below threshold {slot.low_stock_threshold}",
            dedupe_key=f"low:{slot.id}",
            source="SYSTEM",
            cooldown_seconds=cooldown(),
        )
