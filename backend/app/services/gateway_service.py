import uuid

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.metrics import metrics
from app.integrations.mqtt.schemas import CommandAck, ControlStatus, DispenseResultMessage, OtaProgressMessage, SensorTelemetry
from app.integrations.mqtt.topics import parse_topic
from app.models import Device, Machine, ProcessedMessage, Telemetry
from app.repositories.store import get_device_by_code, get_machine, get_slot
from app.services.alert_service import cooldown, ensure_alert
from app.services.dispense_service import ApplyOutcome, apply_ack, apply_result
from app.services.events import emit
from app.services.firmware_service import apply_ota_progress
from app.services.outbox_service import enqueue_sync
from app.utils.time import utcnow

log = get_logger("gateway")


async def handle_message(session: AsyncSession, topic: str, payload: dict) -> ApplyOutcome | None:
    parsed = parse_topic(topic)
    if parsed is None:
        metrics.incr("mqtt_ignored")
        log.warning("ignored mqtt topic", extra={"fields": {"event_type": "mqtt_ignored_topic", "topic": topic}})
        return None
    machine_code, kind = parsed
    if not isinstance(payload, dict):
        metrics.incr("mqtt_invalid")
        return None
    # Results are idempotent by the locked machine/command, not transient message_id.
    # Validate before duplicate handling so an invalid machine cannot elicit an ACK.
    if kind in {"control/ack", "control/result"}:
        try:
            message = (CommandAck if kind == "control/ack" else DispenseResultMessage).model_validate(payload)
        except ValidationError:
            metrics.incr("mqtt_invalid")
            log.warning("invalid command message", extra={"fields": {"event_type": "mqtt_invalid_payload", "topic": topic}})
            return None
        if message.machine_id != machine_code:
            metrics.incr("mqtt_invalid")
            log.warning("topic and payload machine mismatch", extra={"fields": {"event_type": "mqtt_machine_mismatch", "topic": topic}})
            return None
        if kind == "control/ack":
            await apply_ack(session, message.model_dump(mode="json"))
            return None
        outcome = await apply_result(session, message.model_dump(mode="json"))
        if outcome.transaction_id is not None:
            outcome.result_command_id = message.command_id
        return outcome
    message_id = payload.get("message_id")
    if isinstance(message_id, str) and message_id:
        if not await _reserve_message(session, message_id, topic):
            metrics.incr("mqtt_duplicate")
            return None
    try:
        if kind == "sensor/telemetry":
            await _sensor(session, machine_code, payload)
        elif kind == "control/status":
            await _control_status(session, machine_code, payload)
        elif kind == "control/ota":
            progress = OtaProgressMessage.model_validate(payload)
            if progress.machine_id != machine_code:
                metrics.incr("mqtt_invalid")
                return None
            await apply_ota_progress(session, progress.model_dump(mode="json"))
        elif kind == "ai/prediction":
            await _external_prediction(session, machine_code, payload)
    except ValidationError:
        metrics.incr("mqtt_invalid")
        log.warning("invalid mqtt payload", extra={"fields": {"event_type": "mqtt_invalid_payload", "topic": topic}})
    return None


async def _reserve_message(session: AsyncSession, message_id: str, topic: str) -> bool:
    try:
        async with session.begin_nested():
            session.add(ProcessedMessage(message_id=message_id[:64], topic=topic[:200]))
            await session.flush()
        return True
    except IntegrityError:
        return False


async def _touch_machine(session: AsyncSession, machine: Machine, device: Device) -> None:
    now = utcnow()
    device.last_seen_at = now
    device.status = "ONLINE"
    previous = machine.status
    machine.last_seen_at = now
    if previous == "OFFLINE":
        machine.status = "ONLINE"
        emit(machine.machine_code, "machine.status_changed", {"status": "ONLINE", "previous": previous})
        await enqueue_sync(
            session,
            aggregate_type="machine",
            aggregate_id=str(machine.id),
            machine_code=machine.machine_code,
            kind="attributes",
            data={"machine_status": "ONLINE"},
        )


async def _resolve_device(session: AsyncSession, machine_code: str, device_code: str) -> tuple[Machine, Device] | None:
    machine = await get_machine(session, machine_code)
    if machine is None:
        log.warning("telemetry for unknown machine", extra={"fields": {"event_type": "unknown_machine", "machine_id": machine_code}})
        return None
    device = await get_device_by_code(session, device_code)
    if device is None or device.machine_id != machine.id:
        if not get_settings().allow_device_auto_register:
            log.warning(
                "telemetry for unregistered device",
                extra={"fields": {"event_type": "unknown_device", "machine_id": machine_code, "device_id": device_code}},
            )
            return None
        device = Device(
            machine_id=machine.id,
            device_code=device_code,
            device_type="SENSOR_NODE" if "sensor" in device_code.lower() else "CONTROL_NODE",
            connection_type="MQTT",
            status="ONLINE",
        )
        session.add(device)
        await session.flush()
    return machine, device


async def _sensor(session: AsyncSession, machine_code: str, payload: dict) -> None:
    data = SensorTelemetry.model_validate(payload)
    if data.machine_id != machine_code:
        metrics.incr("mqtt_invalid")
        return
    resolved = await _resolve_device(session, machine_code, data.device_id)
    if resolved is None:
        return
    machine, device = resolved
    if data.sensor_online is not False:
        await _touch_machine(session, machine, device)
    body = data.model_dump(mode="json")
    session.add(
        Telemetry(
            machine_id=machine.id,
            device_id=device.id,
            telemetry_type=data.telemetry_type,
            payload=body,
            device_timestamp=data.device_timestamp,
            received_at=utcnow(),
        )
    )
    if data.door_open is True and not machine.maintenance_mode and machine.status != "MAINTENANCE":
        await ensure_alert(
            session,
            machine=machine,
            slot_id=None,
            alert_type="UNAUTHORIZED_DOOR_OPEN",
            severity="CRITICAL",
            message="Door opened while the machine is not in maintenance mode",
            dedupe_key=f"door:{machine.id}",
            source="RULE",
            cooldown_seconds=cooldown(),
        )
    if data.inventory_authoritative and data.slot_code is not None and data.current_stock is not None:
        slot = await get_slot(session, machine.id, data.slot_code)
        if slot is not None and 0 <= data.current_stock <= slot.capacity and slot.current_stock != data.current_stock:
            slot.current_stock = data.current_stock
            emit(machine.machine_code, "inventory.updated", {"slot_code": slot.slot_code, "current_stock": slot.current_stock})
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
    await enqueue_sync(
        session,
        aggregate_type="telemetry",
        aggregate_id=None,
        machine_code=machine.machine_code,
        kind="telemetry",
        data={
            "door_open": data.door_open,
            "weight_g": data.weight_g,
            "slot_code": data.slot_code,
            "current_stock": data.current_stock,
            **{f"{data.slot_code}_{key}": body[key] for key in
               ("distance_mm", "sensor_status", "sensor_online", "stock", "servo", "angle_deg")
               if data.slot_code and body.get(key) is not None},
        },
    )
    emit(machine.machine_code, "telemetry.received", {"device_id": device.device_code, "telemetry_type": data.telemetry_type})


async def _control_status(session: AsyncSession, machine_code: str, payload: dict) -> None:
    data = ControlStatus.model_validate(payload)
    if data.machine_id != machine_code:
        metrics.incr("mqtt_invalid")
        return
    resolved = await _resolve_device(session, machine_code, data.device_id)
    if resolved is None:
        return
    machine, device = resolved
    if data.status != "OFFLINE":
        await _touch_machine(session, machine, device)
    else:
        device.status = "OFFLINE"
        await session.flush()
        devices = (await session.scalars(select(Device).where(Device.machine_id == machine.id))).all()
        if all(item.status == "OFFLINE" for item in devices) and machine.status == "ONLINE":
            machine.status = "OFFLINE"
            emit(machine.machine_code, "machine.status_changed", {"status": "OFFLINE"})
    if data.firmware_version:
        device.firmware_version = data.firmware_version
        if device.device_type == "CONTROL_NODE":
            machine.firmware_version = data.firmware_version
    if data.status == "ERROR":
        device.status = "ERROR"
    session.add(
        Telemetry(
            machine_id=machine.id,
            device_id=device.id,
            telemetry_type="control_status",
            payload=data.model_dump(mode="json"),
            received_at=utcnow(),
        )
    )
    await enqueue_sync(
        session,
        aggregate_type="device",
        aggregate_id=str(device.id),
        machine_code=machine.machine_code,
        kind="attributes",
        data={
            "firmware_version": machine.firmware_version,
            **({"device_control_online": device.status == "ONLINE"} if device.device_type == "CONTROL_NODE"
               else {"device_sensor_online": device.status == "ONLINE"}),
        },
    )


async def _external_prediction(session: AsyncSession, machine_code: str, payload: dict) -> None:
    machine = await get_machine(session, machine_code)
    if machine is None or payload.get("machine_id") not in {None, machine_code}:
        return
    from app.models import AIPrediction

    prediction = AIPrediction(
        machine_id=machine.id,
        model_name=str(payload.get("model_name") or "external")[:64],
        model_version=str(payload.get("model_version") or "0")[:32],
        prediction=str(payload.get("prediction") or "MODEL_UNAVAILABLE")[:64],
        confidence=float(payload.get("confidence") or 0),
        inference_latency_ms=float(payload.get("inference_latency_ms") or 0),
        source=str(payload.get("source") or "model")[:16],
        features=payload.get("features") if isinstance(payload.get("features"), dict) else None,
    )
    session.add(prediction)
    await session.flush()
    emit(
        machine.machine_code,
        "ai.prediction_created",
        {"prediction_id": str(prediction.id), "prediction": prediction.prediction, "source": prediction.source},
    )


async def mark_stale_devices(session: AsyncSession) -> int:
    settings = get_settings()
    now = utcnow()
    changed = 0
    devices = (await session.scalars(select(Device))).all()
    machines = {machine.id: machine for machine in (await session.scalars(select(Machine))).all()}
    by_machine: dict[uuid.UUID, list[Device]] = {}
    for device in devices:
        by_machine.setdefault(device.machine_id, []).append(device)
        if device.status == "OFFLINE":
            continue
        seen = device.last_seen_at
        if seen is None:
            age = settings.heartbeat_timeout_seconds + 1
        else:
            if seen.tzinfo is None:
                from datetime import timezone

                seen = seen.replace(tzinfo=timezone.utc)
            age = (now - seen).total_seconds()
        if age <= settings.heartbeat_timeout_seconds:
            continue
        device.status = "OFFLINE"
        changed += 1
        machine = machines.get(device.machine_id)
        if machine is None:
            continue
        emit(machine.machine_code, "device.offline", {"device_id": device.device_code, "device_type": device.device_type})
        await ensure_alert(
            session,
            machine=machine,
            slot_id=None,
            alert_type="DEVICE_OFFLINE",
            severity="WARNING",
            message=f"Device {device.device_code} heartbeat is stale",
            dedupe_key=f"offline:{device.id}",
            source="SYSTEM",
            cooldown_seconds=cooldown(),
        )
    for machine_id, group in by_machine.items():
        machine = machines.get(machine_id)
        if machine is None or machine.status in {"MAINTENANCE", "ERROR"}:
            continue
        if group and all(item.status == "OFFLINE" for item in group) and machine.status != "OFFLINE":
            machine.status = "OFFLINE"
            changed += 1
            emit(machine.machine_code, "machine.status_changed", {"status": "OFFLINE"})
            await enqueue_sync(
                session,
                aggregate_type="machine",
                aggregate_id=str(machine.id),
                machine_code=machine.machine_code,
                kind="attributes",
                data={"machine_status": "OFFLINE"},
            )
    return changed
