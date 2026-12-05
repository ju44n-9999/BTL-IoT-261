import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.exceptions import AppError
from app.models import Machine, Slot, User
from app.repositories.store import get_machine, get_slot
from app.schemas.dto import AnalyzeIn, Page, PredictionOut
from app.services.ai_client import fetch_models, fetch_prediction
from app.services.prediction_service import list_predictions, store_prediction

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/analyze", response_model=PredictionOut)
async def analyze(
    body: AnalyzeIn,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("OPERATOR")),
) -> PredictionOut:
    machine = await get_machine(session, body.machine_id)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    slot = await get_slot(session, machine.id, body.slot_code) if body.slot_code else None
    result = await fetch_prediction(body.model_dump(mode="json"))
    result.features = body.model_dump(mode="json")
    if body.transaction_id is not None:
        from app.models import DispenseTransaction

        tx = await session.get(DispenseTransaction, body.transaction_id)
        if tx is None or tx.machine_id != machine.id:
            raise AppError("TRANSACTION_NOT_FOUND", "Transaction not found", 404)
    row = await store_prediction(
        session,
        machine=machine,
        transaction_id=body.transaction_id,
        result=result,
        slot=slot,
    )
    return PredictionOut.model_validate(row)


@router.get("/predictions", response_model=Page)
async def predictions(
    machine_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Page:
    rows, total = await list_predictions(session, machine_id, page, page_size)
    return Page(items=[PredictionOut.model_validate(row) for row in rows], total=total, page=page, page_size=page_size)


@router.get("/models")
async def models(_: User = Depends(get_current_user)) -> dict:
    return await fetch_models()
