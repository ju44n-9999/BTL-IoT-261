import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Device, Machine, Slot


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except (ValueError, TypeError):
        return False
    return True


async def get_machine(session: AsyncSession, ref: str) -> Machine | None:
    if _is_uuid(ref):
        machine = await session.get(Machine, uuid.UUID(ref))
        if machine is not None:
            return machine
    return await session.scalar(select(Machine).where(Machine.machine_code == ref))


async def get_device_by_code(session: AsyncSession, device_code: str) -> Device | None:
    return await session.scalar(select(Device).where(Device.device_code == device_code))


async def get_slot(session: AsyncSession, machine_id: uuid.UUID, slot_code: str) -> Slot | None:
    return await session.scalar(select(Slot).where(Slot.machine_id == machine_id, Slot.slot_code == slot_code))


def maybe_for_update(session: AsyncSession, statement):
    bind = session.bind
    if bind is not None and bind.dialect.name != "sqlite":
        return statement.with_for_update()
    return statement
