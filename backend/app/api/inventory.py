import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models import User
from app.schemas.dto import LowStockOut, SlotOut, SlotPatch
from app.services import inventory_service
from pydantic import BaseModel, Field

router = APIRouter(tags=["inventory"])


class RestockIn(BaseModel):
    quantity: int = Field(gt=0, le=1000)


@router.get("/machines/{machine_id}/slots", response_model=list[SlotOut])
async def list_slots(
    machine_id: str,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[SlotOut]:
    _machine, rows = await inventory_service.list_slots(session, machine_id)
    return [SlotOut.model_validate(row) for row in rows]


@router.patch("/slots/{slot_id}", response_model=SlotOut)
async def patch_slot(
    slot_id: uuid.UUID,
    body: SlotPatch,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
) -> SlotOut:
    slot = await inventory_service.update_slot(session, slot_id, body.model_dump(exclude_unset=True), user.username, user.id)
    return SlotOut.model_validate(slot)


@router.post("/slots/{slot_id}/restock", response_model=SlotOut)
async def restock(
    slot_id: uuid.UUID,
    body: RestockIn,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
) -> SlotOut:
    slot = await inventory_service.restock(session, slot_id, body.quantity, user.username, user.id)
    return SlotOut.model_validate(slot)


@router.get("/inventory/low-stock", response_model=list[LowStockOut])
async def low_stock(
    machine_id: str | None = None,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[LowStockOut]:
    rows = await inventory_service.low_stock(session, machine_id)
    return [
        LowStockOut(
            id=slot.id,
            machine_id=slot.machine_id,
            slot_code=slot.slot_code,
            product_id=slot.product_id,
            capacity=slot.capacity,
            current_stock=slot.current_stock,
            low_stock_threshold=slot.low_stock_threshold,
            is_enabled=slot.is_enabled,
            locked=slot.locked,
            machine_code=machine.machine_code,
        )
        for slot, machine in rows
    ]
