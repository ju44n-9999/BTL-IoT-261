import uuid
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import command_id_var, get_logger, machine_id_var, transaction_id_var
from app.core.metrics import metrics
from app.integrations.mqtt.topics import command_topic, result_ack_topic
from app.integrations.transport import hub
from app.models import Device, DeviceCommand, DispenseTransaction, Machine, Product, Slot, PurchaseOrder
from app.repositories.store import get_machine, maybe_for_update
from app.services.alert_service import cooldown, ensure_alert
from app.services.audit_service import write_audit
from app.services.events import emit
from app.services.outbox_service import enqueue_sync
from app.services.state_machine import INFLIGHT, can_transition
from app.utils.pagination import page_window
from app.utils.time import ensure_utc, utcnow

log = get_logger("dispense")


class ApplyOutcome:
    def __init__(self, transaction_id: uuid.UUID | None = None, analyze: bool = False, machine_code: str | None = None):
        self.transaction_id = transaction_id
        self.analyze = analyze
        self.machine_code = machine_code
        self.result_command_id: str | None = None


async def request_dispense(
    session: AsyncSession,
    *,
    machine_ref: str,
    slot_code: str,
    request_id: str,
    source: str,
    actor: str,
    actor_user_id=None,
    payment_order_id: uuid.UUID | None = None,
) -> tuple[DispenseTransaction, bool]:
    if payment_order_id is None and request_id.startswith("order_"):
        raise AppError("RESERVED_REQUEST_ID", "This request ID namespace is reserved for paid orders", 409)
    existing = await session.scalar(select(DispenseTransaction).where(DispenseTransaction.request_id == request_id))
    if existing is not None:
        if payment_order_id is not None:
            from app.models import PurchaseOrder
            linked = await session.get(PurchaseOrder, payment_order_id)
            if linked is None or linked.dispense_transaction_id != existing.id or existing.source != "BANK_TRANSFER":
                raise AppError("ORDER_DISPENSE_CONFLICT", "Order is not linked to this dispense", 409)
        return existing, False

    machine = await get_machine(session, machine_ref)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    machine = await session.scalar(maybe_for_update(session, select(Machine).where(Machine.id == machine.id)).execution_options(populate_existing=True))
    if machine.maintenance_mode or machine.status == "MAINTENANCE":
        raise AppError("MACHINE_MAINTENANCE", "Machine is in maintenance", 409)
    if machine.status != "ONLINE":
        raise AppError("MACHINE_UNAVAILABLE", f"Machine is {machine.status}", 409)

    slot = await session.scalar(
        maybe_for_update(session, select(Slot).where(Slot.machine_id == machine.id, Slot.slot_code == slot_code))
    )
    if slot is None:
        raise AppError("SLOT_NOT_FOUND", "Slot not found", 404)
    if not slot.is_enabled or slot.locked:
        raise AppError("SLOT_LOCKED", "Slot is locked or disabled", 409)
    if slot.current_stock <= 0:
        raise AppError("SLOT_EMPTY", "Slot is empty", 409)
    from app.services.payment_service import reserved_units
    if slot.current_stock <= await reserved_units(session, slot.id, payment_order_id):
        raise AppError("STOCK_RESERVED", "Stock is reserved for a checkout", 409)
    if payment_order_id is not None:
        from app.models import PurchaseOrder
        order = await session.get(PurchaseOrder, payment_order_id)
        if order is None or order.slot_id != slot.id or order.payment_status != "PAID" or order.status != "PAID":
            raise AppError("ORDER_NOT_PAID", "A paid order is required", 409)

    inflight = await session.scalar(
        select(DispenseTransaction.id).where(
            DispenseTransaction.slot_id == slot.id,
            DispenseTransaction.status.in_(tuple(INFLIGHT)),
        )
    )
    if inflight is not None:
        raise AppError("SLOT_BUSY", "A dispense is already in progress for this slot", 409)

    control = await session.scalar(
        select(Device).where(Device.machine_id == machine.id, Device.device_type == "CONTROL_NODE")
    )
    if control is None:
        raise AppError("NO_CONTROL_NODE", "Control node is not registered", 409)

    now = utcnow()
    tx_id = uuid.uuid4()
    command_id = f"cmd_{tx_id.hex[:16]}"
    transaction_code = f"txn_{tx_id.hex[:16]}"
    payload = {
        "schema_version": 1,
        "command_id": command_id,
        "machine_id": machine.machine_code,
        "slot_code": slot.slot_code,
        "action": "DISPENSE",
        "issued_at": now.isoformat(),
        "transaction_code": transaction_code,
    }
    tx = DispenseTransaction(
        id=tx_id,
        transaction_code=transaction_code,
        request_id=request_id,
        machine_id=machine.id,
        slot_id=slot.id,
        product_id=slot.product_id,
        status="PENDING",
        requested_at=now,
        command_id=command_id,
        retry_count=0,
        stock_decremented=False,
        source=source,
        requested_by=actor,
    )
    command = DeviceCommand(
        command_id=command_id,
        machine_id=machine.id,
        device_id=control.id,
        transaction_id=tx.id,
        action="DISPENSE",
        payload=payload,
        status="CREATED",
        source=source,
    )
    session.add(tx)
    if payment_order_id is not None:
        order.dispense_transaction_id = tx.id
        order.status = "DISPENSING"
    try:
        await session.flush()
        session.add(command)
        if payment_order_id is not None:
            from app.services.payment_service import queue_display
            await queue_display(session, order)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raced = await session.scalar(select(DispenseTransaction).where(DispenseTransaction.request_id == request_id))
        if raced is not None:
            return raced, False
        message = str(getattr(exc, "orig", exc))
        log.warning(
            "dispense insert conflict",
            extra={"fields": {"event_type": "dispense_conflict", "detail": message}},
        )
        if "inflight" in message.lower() or "slot_id" in message.lower():
            raise AppError("SLOT_BUSY", "A dispense is already in progress for this slot", 409) from None
        raise AppError("DISPENSE_CONFLICT", "The dispense request conflicts with existing data", 409) from None

    machine_id_var.set(machine.machine_code)
    transaction_id_var.set(str(tx.id))
    command_id_var.set(command_id)
    try:
        await hub.impl.publish(command_topic(machine.machine_code), payload, qos=1, retain=False)
    except Exception as exc:
        failed_at = utcnow()
        await session.execute(
            update(DispenseTransaction)
            .where(DispenseTransaction.id == tx.id, DispenseTransaction.status == "PENDING")
            .values(status="FAILED", failure_reason="PUBLISH_FAILED", completed_at=failed_at, updated_at=failed_at)
        )
        await session.execute(
            update(DeviceCommand)
            .where(DeviceCommand.command_id == command_id, DeviceCommand.status == "CREATED")
            .values(status="FAILED")
        )
        await write_audit(
            session,
            actor_label=actor,
            actor_user_id=actor_user_id,
            action="DISPENSE_PUBLISH_FAILED",
            entity_type="dispense_transaction",
            entity_id=str(tx.id),
            detail={"command_id": command_id, "error": type(exc).__name__},
        )
        await session.commit()
        await session.refresh(tx)
        log.warning(
            "dispense command was not published",
            extra={"fields": {"event_type": "dispense_publish_failed", "machine_id": machine.machine_code}},
        )
        return tx, True

    sent_at = utcnow()
    await session.execute(
        update(DispenseTransaction)
        .where(DispenseTransaction.id == tx.id, DispenseTransaction.status == "PENDING")
        .values(status="DISPATCHED", started_at=sent_at, updated_at=sent_at)
    )
    await session.execute(
        update(DeviceCommand)
        .where(DeviceCommand.command_id == command_id, DeviceCommand.status == "CREATED")
        .values(status="SENT", sent_at=sent_at)
    )
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="DISPENSE_REQUESTED",
        entity_type="dispense_transaction",
        entity_id=str(tx.id),
        detail={"command_id": command_id, "slot_code": slot.slot_code, "source": source},
    )
    await enqueue_sync(
        session,
        aggregate_type="dispense",
        aggregate_id=str(tx.id),
        machine_code=machine.machine_code,
        kind="telemetry",
        data={"dispense_status": "DISPATCHED", "slot_code": slot.slot_code, "command_id": command_id},
    )
    await session.commit()
    await session.refresh(tx)
    emit(
        machine.machine_code,
        "dispense.started",
        {"transaction_id": str(tx.id), "transaction_code": tx.transaction_code, "slot_code": slot.slot_code, "command_id": command_id},
    )
    log.info(
        "dispense command dispatched",
        extra={"fields": {"event_type": "dispense_dispatched", "machine_id": machine.machine_code, "command_id": command_id}},
    )
    return tx, True


async def cancel_dispense(session: AsyncSession, transaction_id: uuid.UUID, actor: str, actor_user_id=None) -> DispenseTransaction:
    tx = await session.get(DispenseTransaction, transaction_id)
    if tx is None:
        raise AppError("TRANSACTION_NOT_FOUND", "Transaction not found", 404)
    if tx.status not in {"PENDING", "DISPATCHED"}:
        raise AppError("NOT_CANCELLABLE", f"Transaction in status {tx.status} cannot be cancelled", 409)
    previous = tx.status
    if not can_transition(previous, "CANCELLED"):
        raise AppError("NOT_CANCELLABLE", f"Transaction in status {tx.status} cannot be cancelled", 409)
    tx.status = "CANCELLED"
    tx.failure_reason = "CANCELLED"
    tx.completed_at = utcnow()
    command = await _command(session, tx.command_id)
    if command is not None:
        command.status = "CANCELLED"
    machine = await session.get(Machine, tx.machine_id)
    slot = await session.get(Slot, tx.slot_id)
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="DISPENSE_CANCELLED",
        entity_type="dispense_transaction",
        entity_id=str(tx.id),
        detail={"command_id": tx.command_id},
    )
    await session.commit()
    if previous == "DISPATCHED" and machine is not None:
        cancel_payload = {
            "schema_version": 1,
            "command_id": tx.command_id,
            "machine_id": machine.machine_code,
            "slot_code": slot.slot_code if slot else "",
            "action": "CANCEL",
            "issued_at": utcnow().isoformat(),
        }
        try:
            await hub.impl.publish(command_topic(machine.machine_code), cancel_payload, qos=1, retain=False)
        except Exception:
            log.warning("cancel command was not published", extra={"fields": {"event_type": "dispense_cancel_publish_failed"}})
    if machine is not None:
        emit(
            machine.machine_code,
            "dispense.failed",
            {"transaction_id": str(tx.id), "status": "CANCELLED", "slot_code": slot.slot_code if slot else None},
        )
    return tx


async def _locked_transaction(session: AsyncSession, statement, machine_code=None):
    candidate = await session.scalar(statement)
    if candidate is None:
        log.warning("message for unknown command", extra={"fields": {"event_type": "dispense_unknown_command"}})
        return None
    machine = await session.get(Machine, candidate.machine_id)
    if machine is None or (machine_code is not None and machine.machine_code != machine_code):
        log.warning("command owner does not match message machine", extra={"fields": {
            "event_type": "dispense_machine_mismatch", "command_id": candidate.command_id,
            "machine_id": machine_code}})
        return None
    # Keep the same lock order as checkout: machine -> slot -> transaction -> order.
    await session.scalar(maybe_for_update(session, select(Machine).where(Machine.id == candidate.machine_id)))
    await session.scalar(maybe_for_update(session, select(Slot).where(Slot.id == candidate.slot_id)))
    return await session.scalar(maybe_for_update(session, statement).execution_options(populate_existing=True))


async def _sync_payment(session: AsyncSession, tx: DispenseTransaction):
    from app.services.payment_service import sync_order
    await session.flush()
    orders = (await session.scalars(maybe_for_update(session, select(PurchaseOrder).where(
        PurchaseOrder.dispense_transaction_id == tx.id)).execution_options(populate_existing=True))).all()
    for order in orders:
        await sync_order(session, order)


async def apply_ack(session: AsyncSession, payload: dict) -> None:
    tx = await _locked_transaction(session, select(DispenseTransaction).where(DispenseTransaction.command_id == payload["command_id"]), payload.get("machine_id"))
    command = await _command(session, payload["command_id"])
    if tx is None or command is None or command.machine_id != tx.machine_id:
        log.warning("ack for unknown command", extra={"fields": {"event_type": "dispense_unknown_ack", "command_id": payload["command_id"]}})
        return
    now = utcnow()
    if command.acked_at is None:
        command.acked_at = now
    accepted = payload.get("accepted", True)
    if tx.status in {"PENDING", "DISPATCHED"} and accepted and can_transition(tx.status, "IN_PROGRESS"):
        tx.status = "IN_PROGRESS"
        command.status = "ACKED"
        log.info("dispense acknowledged", extra={"fields": {"event_type": "dispense_ack", "command_id": tx.command_id}})
        return
    if tx.status in {"PENDING", "DISPATCHED"} and not accepted and can_transition(tx.status, "FAILED"):
        tx.status = "FAILED"
        tx.failure_reason = "DEVICE_REJECTED"
        tx.completed_at = now
        command.status = "FAILED"
        await _sync_payment(session, tx)
        return
    if tx.status in {"TIMEOUT", "UNKNOWN", "CANCELLED", "FAILED", "SUCCESS", "IN_PROGRESS"}:
        log.info(
            "late or duplicate acknowledgement recorded without a new dispense",
            extra={"fields": {"event_type": "dispense_late_ack", "command_id": tx.command_id, "status": tx.status}},
        )


async def apply_result(session: AsyncSession, payload: dict) -> ApplyOutcome:
    tx = await _locked_transaction(session, select(DispenseTransaction).where(DispenseTransaction.command_id == payload["command_id"]), payload.get("machine_id"))
    if tx is None:
        log.warning("result for unknown command", extra={"fields": {"event_type": "dispense_unknown_result"}})
        return ApplyOutcome()
    machine = await session.get(Machine, tx.machine_id)
    reported = payload["status"]
    if reported == "SIMULATED_SUCCESS":
        order = await session.scalar(select(PurchaseOrder).where(PurchaseOrder.dispense_transaction_id == tx.id))
        if tx.status == "SIMULATED_SUCCESS":
            return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
        if tx.status in {"PENDING", "DISPATCHED", "IN_PROGRESS", "TIMEOUT", "UNKNOWN"}:
            permitted = order is not None and order.sandbox and order.payment_status == "PAID" and order.refund_status == "NONE"
            tx.status = "SIMULATED_SUCCESS" if permitted else "UNKNOWN"
            tx.failure_reason = "SIMULATED_SUCCESS" if permitted else "SIMULATION_REQUIRES_REVIEW"
            tx.result_payload = _jsonable(payload)
            tx.completed_at = utcnow()
            command = await _command(session, tx.command_id)
            if permitted and command is not None:
                command.status = "COMPLETED"
                command.completed_at = tx.completed_at
            await _sync_payment(session, tx)
            await _emit_terminal(session, tx, tx.status)
        return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
    unverified = reported == "SUCCESS" and payload.get("drop_detected") is not True
    if unverified:
        reason = "MISSING_DROP_EVIDENCE"
        if tx.status == "UNKNOWN" and tx.failure_reason == reason:
            return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
        if tx.status in {"PENDING", "DISPATCHED", "IN_PROGRESS", "TIMEOUT", "UNKNOWN"}:
            tx.status = "UNKNOWN"
            tx.failure_reason = reason
            tx.result_payload = _jsonable(payload)
            tx.completed_at = utcnow()
            await _sync_payment(session, tx)
            await _emit_terminal(session, tx, "UNKNOWN")
        return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
    if reported == "SUCCESS":
        order = await session.scalar(select(PurchaseOrder).where(PurchaseOrder.dispense_transaction_id == tx.id))
        if order is not None and order.payment_status != "PAID":
            if tx.status != "SUCCESS":
                tx.status = "UNKNOWN"
                tx.failure_reason = "INVALID_PAYMENT_STATE"
                tx.result_payload = _jsonable(payload)
                tx.completed_at = utcnow()
                await _sync_payment(session, tx)
            return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
    if tx.status == reported and (reported != "SUCCESS" or tx.stock_decremented):
        return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
    if tx.status == "SUCCESS":
        if reported == "SUCCESS" and payload.get("drop_detected") is True and not tx.stock_decremented:
            await _mark_success(session, tx, machine, payload)
            await _sync_payment(session, tx)
            return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
        return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
    if reported == "SUCCESS" and tx.failure_reason == "PUBLISH_FAILED":
        tx.status = "UNKNOWN"
        tx.failure_reason = "CONFLICT_PUBLISH_FAILED"
        tx.result_payload = payload
        tx.completed_at = utcnow()
        await _sync_payment(session, tx)
        return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
    if reported == "SUCCESS":
        if tx.status not in {"FAILED", "CANCELLED", "TIMEOUT", "UNKNOWN", "DISPATCHED", "IN_PROGRESS", "PENDING", "SIMULATED_SUCCESS"}:
            return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
        if not can_transition(tx.status, "SUCCESS") and tx.status not in {"FAILED", "CANCELLED", "TIMEOUT", "UNKNOWN"}:
            return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
        await _mark_success(session, tx, machine, payload)
        await _sync_payment(session, tx)
        return ApplyOutcome(tx.id, True, machine.machine_code if machine else None)
    if reported == "FAILED":
        if not can_transition(tx.status, "FAILED") and tx.status != "FAILED":
            return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)
        await _mark_failed(session, tx, machine, payload)
        await _sync_payment(session, tx)
        return ApplyOutcome(tx.id, True, machine.machine_code if machine else None)
    return ApplyOutcome(tx.id, False, machine.machine_code if machine else None)


async def publish_result_ack(machine_code: str, command_id: str) -> None:
    try:
        await hub.impl.publish(
            result_ack_topic(machine_code),
            {"schema_version": 1, "command_id": command_id, "machine_id": machine_code, "status": "RECEIVED"},
            qos=1,
            retain=False,
        )
    except Exception:
        log.warning("result ack was not published", extra={"fields": {"event_type": "result_ack_failed", "command_id": command_id}})


async def reconcile_timeouts(session: AsyncSession) -> int:
    """Move stuck transactions to TIMEOUT or UNKNOWN. Never publishes a new dispense."""
    settings = get_settings()
    now = utcnow()
    changed = 0
    rows = (
        await session.scalars(
            select(DispenseTransaction).where(DispenseTransaction.status.in_(("PENDING", "DISPATCHED", "IN_PROGRESS")))
        )
    ).all()
    for tx in rows:
        command = await _command(session, tx.command_id)
        anchor = ensure_utc(tx.started_at or tx.requested_at)
        if anchor is None:
            continue
        age = (now - anchor).total_seconds()
        if tx.status == "PENDING" and command is not None and command.sent_at is None and age >= settings.dispense_ack_timeout_seconds:
            tx.status = "FAILED"
            tx.failure_reason = "NOT_SENT"
            tx.completed_at = now
            command.status = "FAILED"
            changed += 1
            continue
        if tx.status == "DISPATCHED" and age >= settings.dispense_ack_timeout_seconds and (command is None or command.acked_at is None):
            if can_transition(tx.status, "TIMEOUT"):
                tx.status = "TIMEOUT"
                tx.failure_reason = "NO_ACK"
                tx.completed_at = now
                if command is not None:
                    command.status = "TIMED_OUT"
                changed += 1
                await _emit_terminal(session, tx, "TIMEOUT")
            continue
        if tx.status == "IN_PROGRESS" and age >= settings.dispense_result_timeout_seconds:
            if can_transition(tx.status, "UNKNOWN"):
                tx.status = "UNKNOWN"
                tx.failure_reason = "NO_RESULT"
                tx.completed_at = now
                if command is not None:
                    command.status = "TIMED_OUT"
                changed += 1
                await _emit_terminal(session, tx, "UNKNOWN")
    if changed:
        log.info("reconciled stuck dispense transactions", extra={"fields": {"event_type": "dispense_reconciled", "count": changed}})
    return changed


async def reconcile_manual(
    session: AsyncSession,
    transaction_id: uuid.UUID,
    outcome: str,
    actor: str,
    reason: str,
    actor_user_id=None,
) -> DispenseTransaction:
    if outcome not in {"SUCCESS", "FAILED"}:
        raise AppError("INVALID_OUTCOME", "Outcome must be SUCCESS or FAILED", 400)
    tx = await _locked_transaction(session, select(DispenseTransaction).where(DispenseTransaction.id == transaction_id))
    if tx is None:
        raise AppError("TRANSACTION_NOT_FOUND", "Transaction not found", 404)
    if tx.status not in {"TIMEOUT", "UNKNOWN"}:
        raise AppError("NOT_RECONCILABLE", "Only TIMEOUT or UNKNOWN transactions can be reconciled", 409)
    machine = await session.get(Machine, tx.machine_id)
    payload = {"status": outcome, "failure_reason": reason, "reconciled": True}
    if outcome == "SUCCESS":
        await _mark_success(session, tx, machine, payload)
    else:
        await _mark_failed(session, tx, machine, payload)
    await _sync_payment(session, tx)
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="DISPENSE_RECONCILED",
        entity_type="dispense_transaction",
        entity_id=str(tx.id),
        detail={"outcome": outcome, "reason": reason},
    )
    return tx


async def list_transactions(
    session: AsyncSession,
    *,
    machine_ref: str | None,
    status: str | None,
    page: int,
    page_size: int,
) -> tuple[list[DispenseTransaction], int]:
    page, page_size, offset = page_window(page, page_size)
    statement = select(DispenseTransaction)
    count_stmt = select(func.count()).select_from(DispenseTransaction)
    if machine_ref:
        machine = await get_machine(session, machine_ref)
        if machine is None:
            return [], 0
        statement = statement.where(DispenseTransaction.machine_id == machine.id)
        count_stmt = count_stmt.where(DispenseTransaction.machine_id == machine.id)
    if status:
        statement = statement.where(DispenseTransaction.status == status)
        count_stmt = count_stmt.where(DispenseTransaction.status == status)
    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        await session.scalars(statement.order_by(DispenseTransaction.requested_at.desc()).offset(offset).limit(page_size))
    ).all()
    return list(rows), total


async def _mark_success(session: AsyncSession, tx: DispenseTransaction, machine: Machine | None, payload: dict) -> None:
    if not tx.stock_decremented:
        slot = await session.scalar(maybe_for_update(session, select(Slot).where(Slot.id == tx.slot_id)))
        if slot is not None and slot.current_stock > 0:
            slot.current_stock -= 1
        tx.stock_decremented = True
        if slot is not None and machine is not None:
            emit(machine.machine_code, "inventory.updated", {"slot_code": slot.slot_code, "current_stock": slot.current_stock})
            await enqueue_sync(
                session,
                aggregate_type="inventory",
                aggregate_id=str(slot.id),
                machine_code=machine.machine_code,
                kind="attributes",
                data={f"stock_{slot.slot_code}": slot.current_stock},
            )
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
    tx.status = "SUCCESS"
    tx.failure_reason = None
    tx.completed_at = utcnow()
    tx.result_payload = _jsonable(payload)
    command = await _command(session, tx.command_id)
    if command is not None:
        command.status = "COMPLETED"
        command.completed_at = tx.completed_at
        if command.sent_at is not None:
            sent = ensure_utc(command.sent_at)
            if sent is not None:
                metrics.observe("command_latency_ms", (tx.completed_at - sent).total_seconds() * 1000)
    metrics.incr("dispense_success")
    if machine is not None:
        slot = await session.get(Slot, tx.slot_id)
        emit(
            machine.machine_code,
            "dispense.completed",
            {
                "transaction_id": str(tx.id),
                "transaction_code": tx.transaction_code,
                "slot_code": slot.slot_code if slot else None,
                "status": "SUCCESS",
            },
        )
        await enqueue_sync(
            session,
            aggregate_type="dispense",
            aggregate_id=str(tx.id),
            machine_code=machine.machine_code,
            kind="telemetry",
            data={"dispense_success": True, "command_id": tx.command_id, "slot_code": slot.slot_code if slot else None},
        )


async def _mark_failed(session: AsyncSession, tx: DispenseTransaction, machine: Machine | None, payload: dict) -> None:
    tx.status = "FAILED"
    tx.failure_reason = str(payload.get("failure_reason") or "DEVICE_FAILED")[:255]
    tx.completed_at = utcnow()
    tx.result_payload = _jsonable(payload)
    command = await _command(session, tx.command_id)
    if command is not None:
        command.status = "FAILED"
        command.completed_at = tx.completed_at
    metrics.incr("dispense_failed")
    slot = await session.get(Slot, tx.slot_id)
    duration = payload.get("duration_ms") or 0
    drop = payload.get("drop_detected")
    if machine is not None and slot is not None and drop is False and duration >= get_settings().rule_jam_duration_ms:
        slot.locked = True
        await ensure_alert(
            session,
            machine=machine,
            slot_id=slot.id,
            alert_type="MOTOR_JAM_SUSPECTED",
            severity="CRITICAL",
            message=f"[rule] Slot {slot.slot_code} may be jammed after {duration} ms without a drop",
            dedupe_key=f"jam:{tx.id}",
            source="RULE",
        )
    elif machine is not None:
        await ensure_alert(
            session,
            machine=machine,
            slot_id=slot.id if slot else None,
            alert_type="DISPENSE_FAILED",
            severity="WARNING",
            message=f"Dispense {tx.transaction_code} failed: {tx.failure_reason}",
            dedupe_key=f"dispense_failed:{tx.id}",
            source="SYSTEM",
        )
    if machine is not None:
        emit(
            machine.machine_code,
            "dispense.failed",
            {
                "transaction_id": str(tx.id),
                "status": "FAILED",
                "slot_code": slot.slot_code if slot else None,
                "failure_reason": tx.failure_reason,
            },
        )
        await enqueue_sync(
            session,
            aggregate_type="dispense",
            aggregate_id=str(tx.id),
            machine_code=machine.machine_code,
            kind="telemetry",
            data={
                "dispense_success": False,
                "command_id": tx.command_id,
                "failure_reason": tx.failure_reason,
                "slot_code": slot.slot_code if slot else None,
            },
        )


async def _emit_terminal(session: AsyncSession, tx: DispenseTransaction, status: str) -> None:
    machine = await session.get(Machine, tx.machine_id)
    slot = await session.get(Slot, tx.slot_id)
    if machine is None:
        return
    emit(
        machine.machine_code,
        "dispense.failed" if status == "TIMEOUT" else "dispense.unknown",
        {"transaction_id": str(tx.id), "status": status, "slot_code": slot.slot_code if slot else None},
    )
    await enqueue_sync(
        session,
        aggregate_type="dispense",
        aggregate_id=str(tx.id),
        machine_code=machine.machine_code,
        kind="telemetry",
        data={"dispense_status": status, "command_id": tx.command_id},
    )


async def _command(session: AsyncSession, command_id: str) -> DeviceCommand | None:
    return await session.scalar(select(DeviceCommand).where(DeviceCommand.command_id == command_id))


def _jsonable(payload: dict) -> dict:
    clean = {}
    for key, value in payload.items():
        if isinstance(value, (str, int, float, bool)) or value is None:
            clean[key] = value
        else:
            clean[key] = str(value)
    return clean


def age_seconds(value) -> float | None:
    current = ensure_utc(value)
    if current is None:
        return None
    return (utcnow() - current).total_seconds()


async def slot_codes_for(session: AsyncSession, transactions: list[DispenseTransaction]) -> dict[uuid.UUID, str]:
    if not transactions:
        return {}
    ids = {item.slot_id for item in transactions}
    rows = (await session.scalars(select(Slot).where(Slot.id.in_(ids)))).all()
    return {row.id: row.slot_code for row in rows}


async def product_name(session: AsyncSession, product_id) -> str | None:
    if product_id is None:
        return None
    product = await session.get(Product, product_id)
    return product.name if product else None
