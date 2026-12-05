import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models import Machine, Slot
from app.repositories.store import get_machine, get_slot
from app.services.audit_service import write_audit
from app.services.dispense_service import request_dispense
from app.services.machine_service import update_machine

ALLOWED_METHODS = frozenset({"dispense", "get_status", "set_maintenance", "lock_slot"})


async def handle_rpc(session: AsyncSession, machine_code: str, method: str, params: dict | None) -> dict:
    """Execute a remote command that arrived through the CoreIOT adapter.

    The method name must be on the allowlist. Parameters are read as data.
    There is no shell, SQL, or arbitrary MQTT publish from this path.
    """
    if method not in ALLOWED_METHODS:
        return {"success": False, "error": "METHOD_NOT_ALLOWED"}
    params = params or {}
    machine = await get_machine(session, machine_code)
    if machine is None:
        return {"success": False, "error": "MACHINE_NOT_FOUND"}
    try:
        if method == "dispense":
            return await _dispense(session, machine, params)
        if method == "get_status":
            return {"success": True, "status": machine.status, "maintenance_mode": machine.maintenance_mode}
        if method == "set_maintenance":
            enabled = bool(params.get("enabled"))
            await update_machine(
                session,
                machine.machine_code,
                {"status": "MAINTENANCE" if enabled else "ONLINE", "maintenance_mode": enabled},
                actor="coreiot",
            )
            await write_audit(
                session,
                actor_label="coreiot",
                action="REMOTE_MAINTENANCE",
                entity_type="machine",
                entity_id=str(machine.id),
                detail={"enabled": enabled},
            )
            return {"success": True, "maintenance_mode": enabled}
        if method == "lock_slot":
            return await _lock_slot(session, machine, params)
    except AppError as exc:
        return {"success": False, "error": exc.code, "message": exc.message}
    return {"success": False, "error": "METHOD_NOT_ALLOWED"}


async def _dispense(session: AsyncSession, machine: Machine, params: dict) -> dict:
    slot_code = params.get("slot_code")
    request_id = params.get("request_id")
    if not isinstance(slot_code, str) or not isinstance(request_id, str) or not slot_code or not request_id:
        return {"success": False, "error": "REQUEST_ID_REQUIRED"}
    tx, created = await request_dispense(
        session,
        machine_ref=machine.machine_code,
        slot_code=slot_code,
        request_id=request_id[:64],
        source="COREIOT",
        actor="coreiot",
    )
    return {
        "success": tx.status not in {"FAILED"},
        "created": created,
        "transaction_id": str(tx.id),
        "transaction_code": tx.transaction_code,
        "command_id": tx.command_id,
        "status": tx.status,
    }


async def _lock_slot(session: AsyncSession, machine: Machine, params: dict) -> dict:
    slot_code = params.get("slot_code")
    if not isinstance(slot_code, str):
        return {"success": False, "error": "SLOT_REQUIRED"}
    slot = await get_slot(session, machine.id, slot_code)
    if slot is None:
        return {"success": False, "error": "SLOT_NOT_FOUND"}
    slot.locked = bool(params.get("locked", True))
    await write_audit(
        session,
        actor_label="coreiot",
        action="REMOTE_LOCK_SLOT",
        entity_type="slot",
        entity_id=str(slot.id),
        detail={"slot_code": slot.slot_code, "locked": slot.locked},
    )
    return {"success": True, "slot_code": slot.slot_code, "locked": slot.locked}


def parse_gateway_rpc(payload: dict) -> tuple[str, str, dict, object] | None:
    """Parse a ThingsBoard gateway RPC envelope. Returns None when it is malformed."""
    if not isinstance(payload, dict):
        return None
    device = payload.get("device")
    data = payload.get("data")
    if not isinstance(device, str) or not isinstance(data, dict):
        return None
    method = data.get("method")
    request_id = data.get("id")
    params = data.get("params") or {}
    if not isinstance(method, str) or request_id is None or not isinstance(params, dict):
        return None
    return device, method, params, request_id


def parse_device_rpc(payload: dict) -> tuple[str, dict, object] | None:
    if not isinstance(payload, dict):
        return None
    method = payload.get("method")
    request_id = payload.get("id")
    params = payload.get("params") or {}
    if not isinstance(method, str) or request_id is None or not isinstance(params, dict):
        return None
    return method, params, request_id
