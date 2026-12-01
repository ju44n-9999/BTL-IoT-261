import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import AIPrediction, DispenseTransaction, Machine, Slot
from app.services.ai_client import PredictionResult, fetch_prediction
from app.services.alert_service import ensure_alert
from app.services.events import emit
from app.services.outbox_service import enqueue_sync
from app.utils.time import utcnow

log = get_logger("ai")


async def store_prediction(
    session: AsyncSession,
    *,
    machine: Machine,
    transaction_id: uuid.UUID | None,
    result: PredictionResult,
    slot: Slot | None,
) -> AIPrediction:
    row = AIPrediction(
        machine_id=machine.id,
        transaction_id=transaction_id,
        model_name=result.model_name[:64],
        model_version=result.model_version[:32],
        prediction=result.prediction[:64],
        confidence=result.confidence,
        inference_latency_ms=result.inference_latency_ms,
        source=result.source[:16],
        features=result.features,
        created_at=utcnow(),
    )
    session.add(row)
    await session.flush()
    emit(
        machine.machine_code,
        "ai.prediction_created",
        {
            "prediction_id": str(row.id),
            "prediction": row.prediction,
            "confidence": row.confidence,
            "source": row.source,
            "model_name": row.model_name,
            "model_version": row.model_version,
        },
    )
    await enqueue_sync(
        session,
        aggregate_type="ai_prediction",
        aggregate_id=str(row.id),
        machine_code=machine.machine_code,
        kind="telemetry",
        data={
            "ai_fault_type": row.prediction,
            "ai_confidence": row.confidence,
            "ai_source": row.source,
            "ai_model": row.model_name,
            "ai_model_version": row.model_version,
        },
    )
    threshold = get_settings().ai_jam_confidence_threshold
    if (
        result.source == "model"
        and result.prediction == "JAM_SUSPECTED"
        and result.confidence >= threshold
        and slot is not None
    ):
        slot.locked = True
        await ensure_alert(
            session,
            machine=machine,
            slot_id=slot.id,
            alert_type="AI_FAULT",
            severity="CRITICAL",
            message=f"Model {result.model_name} suspects a jam on slot {slot.slot_code} (confidence {result.confidence:.2f})",
            dedupe_key=f"ai:{slot.id}:JAM_SUSPECTED",
            source="AI",
        )
    return row


async def analyze_transaction(session: AsyncSession, transaction_id: uuid.UUID) -> AIPrediction | None:
    tx = await session.get(DispenseTransaction, transaction_id)
    if tx is None:
        return None
    machine = await session.get(Machine, tx.machine_id)
    slot = await session.get(Slot, tx.slot_id)
    if machine is None:
        return None
    payload = tx.result_payload or {}
    body = {
        "transaction_id": str(tx.id),
        "machine_id": machine.machine_code,
        "slot_code": slot.slot_code if slot else "",
        "motor_duration_ms": payload.get("duration_ms"),
        "motor_current_ma": payload.get("motor_current_ma"),
        "drop_detected": payload.get("drop_detected"),
        "attempt_count": tx.retry_count + 1,
        "historical_fail_rate": await _fail_rate(session, tx.slot_id),
    }
    try:
        result = await fetch_prediction(body)
    except Exception:
        log.warning("automatic analysis failed", extra={"fields": {"event_type": "ai_analyze_failed", "transaction_id": str(tx.id)}})
        return None
    result.features = body
    return await store_prediction(session, machine=machine, transaction_id=tx.id, result=result, slot=slot)


async def _fail_rate(session: AsyncSession, slot_id: uuid.UUID) -> float:
    rows = (
        await session.scalars(
            select(DispenseTransaction.status)
            .where(DispenseTransaction.slot_id == slot_id)
            .order_by(DispenseTransaction.requested_at.desc())
            .limit(20)
        )
    ).all()
    if not rows:
        return 0.0
    failed = sum(1 for status in rows if status in {"FAILED", "TIMEOUT", "UNKNOWN"})
    return failed / len(rows)


async def list_predictions(session: AsyncSession, machine_ref: str | None, page: int, page_size: int):
    from sqlalchemy import func

    from app.repositories.store import get_machine
    from app.utils.pagination import page_window

    page, page_size, offset = page_window(page, page_size)
    statement = select(AIPrediction)
    counter = select(func.count()).select_from(AIPrediction)
    if machine_ref:
        machine = await get_machine(session, machine_ref)
        if machine is None:
            return [], 0
        statement = statement.where(AIPrediction.machine_id == machine.id)
        counter = counter.where(AIPrediction.machine_id == machine.id)
    total = int(await session.scalar(counter) or 0)
    rows = (
        await session.scalars(statement.order_by(AIPrediction.created_at.desc()).offset(offset).limit(page_size))
    ).all()
    return list(rows), total
