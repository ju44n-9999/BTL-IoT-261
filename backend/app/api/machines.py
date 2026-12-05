import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_admin, require_roles
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.security import hash_secret
from app.models import User
from app.repositories.store import get_machine
from app.schemas.dto import DeviceIn, DeviceOut, MachineIn, MachineOut, MachinePatch, MachineStatusOut, Page
from app.services import machine_service

router = APIRouter(prefix="/machines", tags=["machines"])


@router.get("", response_model=Page)
async def list_machines(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Page:
    rows, total = await machine_service.list_machines(session, page, page_size, status)
    return Page(items=[MachineOut.model_validate(row) for row in rows], total=total, page=page, page_size=page_size)


@router.post("", response_model=MachineOut, status_code=201)
async def create_machine(
    body: MachineIn,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
) -> MachineOut:
    machine = await machine_service.create_machine(session, body.model_dump(), user.username, user.id)
    return MachineOut.model_validate(machine)


@router.get("/{machine_id}", response_model=MachineOut)
async def get_one(
    machine_id: str,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> MachineOut:
    machine = await get_machine(session, machine_id)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    return MachineOut.model_validate(machine)


@router.patch("/{machine_id}", response_model=MachineOut)
async def patch_machine(
    machine_id: str,
    body: MachinePatch,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
) -> MachineOut:
    machine = await machine_service.update_machine(
        session, machine_id, body.model_dump(exclude_unset=True), user.username, user.id
    )
    return MachineOut.model_validate(machine)


@router.get("/{machine_id}/status", response_model=MachineStatusOut)
async def status(
    machine_id: str,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> MachineStatusOut:
    payload = await machine_service.machine_status(session, machine_id)
    return MachineStatusOut.model_validate(payload)


@router.get("/{machine_id}/devices", response_model=list[DeviceOut])
async def devices(
    machine_id: str,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[DeviceOut]:
    rows = await machine_service.list_devices(session, machine_id)
    return [DeviceOut.model_validate(row) for row in rows]


@router.post("/{machine_id}/devices", response_model=DeviceOut, status_code=201)
async def create_device(
    machine_id: str,
    body: DeviceIn,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("OPERATOR")),
) -> DeviceOut:
    token_hash = hash_secret(body.device_token) if body.device_token else None
    device = await machine_service.add_device(session, machine_id, body.model_dump(), token_hash)
    return DeviceOut.model_validate(device)


@router.post("/{machine_id}/slots", status_code=201)
async def create_slot(
    machine_id: str,
    body: dict,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("OPERATOR")),
):
    from app.schemas.dto import SlotIn, SlotOut
    from app.services.inventory_service import create_slot as create

    payload = SlotIn.model_validate(body)
    slot = await create(session, machine_id, payload.model_dump())
    return SlotOut.model_validate(slot)
