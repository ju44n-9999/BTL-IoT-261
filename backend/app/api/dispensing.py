import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.rate_limit import dispense_limiter
from app.models import DispenseTransaction, Machine, Slot, User
from app.schemas.dto import DispenseIn, DispenseOut, Page, ReconcileIn
from app.services import dispense_service

router = APIRouter(prefix="/dispense", tags=["dispense"])


async def _out(session: AsyncSession, tx) -> DispenseOut:
    machine = await session.get(Machine, tx.machine_id)
    slot = await session.get(Slot, tx.slot_id)
    if machine is None or slot is None:
        raise AppError("TRANSACTION_NOT_FOUND", "Transaction relations are missing", 404)
    return DispenseOut(
        transaction_id=tx.id,
        transaction_code=tx.transaction_code,
        command_id=tx.command_id,
        status=tx.status,
        machine_id=machine.id,
        machine_code=machine.machine_code,
        slot_code=slot.slot_code,
        request_id=tx.request_id,
        failure_reason=tx.failure_reason,
        stock_decremented=tx.stock_decremented,
        requested_at=tx.requested_at,
        completed_at=tx.completed_at,
    )


@router.post("", response_model=DispenseOut)
async def dispense(
    body: DispenseIn,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
):
    settings = get_settings()
    host = request.client.host if request.client else "unknown"
    dispense_limiter.check(f"{host}:{user.id}", settings.dispense_rate_limit, settings.dispense_rate_window_seconds)
    tx, created = await dispense_service.request_dispense(
        session,
        machine_ref=body.machine_id,
        slot_code=body.slot_code,
        request_id=body.request_id,
        source="API",
        actor=user.username,
        actor_user_id=user.id,
    )
    payload = await _out(session, tx)
    return JSONResponse(status_code=201 if created else 200, content=json_ready(payload))


@router.get("/history", response_model=Page)
async def history(
    machine_id: str | None = None,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Page:
    rows, total = await dispense_service.list_transactions(
        session, machine_ref=machine_id, status=status, page=page, page_size=page_size
    )
    items = [await _out(session, row) for row in rows]
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.get("/{transaction_id}", response_model=DispenseOut)
async def get_transaction(
    transaction_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> DispenseOut:
    tx = await session.get(DispenseTransaction, transaction_id)
    if tx is None:
        raise AppError("TRANSACTION_NOT_FOUND", "Transaction not found", 404)
    return await _out(session, tx)


@router.post("/{transaction_id}/cancel", response_model=DispenseOut)
async def cancel(
    transaction_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
) -> DispenseOut:
    tx = await dispense_service.cancel_dispense(session, transaction_id, user.username, user.id)
    return await _out(session, tx)


@router.post("/{transaction_id}/reconcile", response_model=DispenseOut)
async def reconcile(
    transaction_id: uuid.UUID,
    body: ReconcileIn,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
) -> DispenseOut:
    tx = await dispense_service.reconcile_manual(session, transaction_id, body.outcome, user.username, body.reason, user.id)
    return await _out(session, tx)


def json_ready(model: DispenseOut) -> dict:
    return model.model_dump(mode="json")
