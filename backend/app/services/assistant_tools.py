import json
from collections.abc import Awaitable, Callable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AIPrediction, Alert, DispenseTransaction, Machine, Product, Slot
from app.repositories.store import get_machine
from app.utils.sanitize import sanitize_untrusted

Tool = Callable[[AsyncSession, str | None], Awaitable[dict]]

REGISTRY: dict[str, Tool] = {}


def _register(name: str):
    def wrap(func: Tool) -> Tool:
        REGISTRY[name] = func
        return func

    return wrap


@_register("get_machine_status")
async def get_machine_status(session: AsyncSession, machine_ref: str | None) -> dict:
    statement = select(Machine)
    if machine_ref:
        machine = await get_machine(session, machine_ref)
        if machine is None:
            return {"machines": []}
        statement = statement.where(Machine.id == machine.id)
    rows = (await session.scalars(statement.order_by(Machine.machine_code))).all()
    return {
        "machines": [
            {
                "machine_code": row.machine_code,
                "name": sanitize_untrusted(row.name, 120),
                "status": row.status,
                "location_label": sanitize_untrusted(row.location_label, 200),
                "maintenance_mode": row.maintenance_mode,
                "firmware_version": row.firmware_version,
                "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
            }
            for row in rows
        ]
    }


@_register("get_inventory_summary")
async def get_inventory_summary(session: AsyncSession, machine_ref: str | None) -> dict:
    statement = select(Slot, Machine, Product).join(Machine, Machine.id == Slot.machine_id).outerjoin(Product, Product.id == Slot.product_id)
    if machine_ref:
        machine = await get_machine(session, machine_ref)
        if machine is None:
            return {"slots": [], "low_stock": [], "total_units": 0}
        statement = statement.where(Slot.machine_id == machine.id)
    rows = (await session.execute(statement.order_by(Machine.machine_code, Slot.slot_code))).all()
    slots = []
    low = []
    for slot, machine, product in rows:
        item = {
            "machine_code": machine.machine_code,
            "slot_code": slot.slot_code,
            "sku": product.sku if product else None,
            "product_name": sanitize_untrusted(product.name, 120) if product else None,
            "current_stock": slot.current_stock,
            "capacity": slot.capacity,
            "low_stock_threshold": slot.low_stock_threshold,
            "locked": slot.locked,
            "is_enabled": slot.is_enabled,
        }
        slots.append(item)
        if slot.is_enabled and slot.current_stock < slot.low_stock_threshold:
            low.append(item)
    return {"slots": slots, "low_stock": low, "total_units": sum(item["current_stock"] for item in slots)}


@_register("get_recent_transactions")
async def get_recent_transactions(session: AsyncSession, machine_ref: str | None) -> dict:
    statement = select(DispenseTransaction, Machine, Slot).join(Machine, Machine.id == DispenseTransaction.machine_id).join(
        Slot, Slot.id == DispenseTransaction.slot_id
    )
    if machine_ref:
        machine = await get_machine(session, machine_ref)
        if machine is None:
            return {"transactions": []}
        statement = statement.where(DispenseTransaction.machine_id == machine.id)
    rows = (
        await session.execute(statement.order_by(DispenseTransaction.requested_at.desc()).limit(10))
    ).all()
    return {
        "transactions": [
            {
                "transaction_code": tx.transaction_code,
                "machine_code": machine.machine_code,
                "slot_code": slot.slot_code,
                "status": tx.status,
                "failure_reason": sanitize_untrusted(tx.failure_reason, 200) if tx.failure_reason else None,
                "requested_at": tx.requested_at.isoformat() if tx.requested_at else None,
            }
            for tx, machine, slot in rows
        ]
    }


@_register("get_active_alerts")
async def get_active_alerts(session: AsyncSession, machine_ref: str | None) -> dict:
    statement = select(Alert, Machine).join(Machine, Machine.id == Alert.machine_id).where(Alert.status != "RESOLVED")
    if machine_ref:
        machine = await get_machine(session, machine_ref)
        if machine is None:
            return {"alerts": []}
        statement = statement.where(Alert.machine_id == machine.id)
    rows = (await session.execute(statement.order_by(Alert.created_at.desc()).limit(20))).all()
    return {
        "alerts": [
            {
                "alert_type": alert.alert_type,
                "severity": alert.severity,
                "status": alert.status,
                "source": alert.source,
                "machine_code": machine.machine_code,
                "message": sanitize_untrusted(alert.message, 300),
                "created_at": alert.created_at.isoformat() if alert.created_at else None,
            }
            for alert, machine in rows
        ]
    }


@_register("get_ai_predictions")
async def get_ai_predictions(session: AsyncSession, machine_ref: str | None) -> dict:
    statement = select(AIPrediction, Machine).join(Machine, Machine.id == AIPrediction.machine_id)
    if machine_ref:
        machine = await get_machine(session, machine_ref)
        if machine is None:
            return {"predictions": []}
        statement = statement.where(AIPrediction.machine_id == machine.id)
    rows = (await session.execute(statement.order_by(AIPrediction.created_at.desc()).limit(10))).all()
    return {
        "predictions": [
            {
                "machine_code": machine.machine_code,
                "prediction": row.prediction,
                "confidence": row.confidence,
                "source": row.source,
                "model_name": row.model_name,
                "model_version": row.model_version,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row, machine in rows
        ]
    }


async def run_tools(session: AsyncSession, names: list[str], machine_ref: str | None) -> tuple[list[str], dict]:
    used: list[str] = []
    data: dict = {}
    for name in names:
        tool = REGISTRY.get(name)
        if tool is None:
            continue
        data[name] = await tool(session, machine_ref)
        used.append(name)
        if len(used) >= 4:
            break
    return used, data


def allowlisted(names: list[str]) -> list[str]:
    return [name for name in names if name in REGISTRY][:4]


def select_tools_from_text(message: str) -> list[str]:
    text = message.lower()
    rules = [
        (("low", "stock", "inventory", "tồn kho", "sắp hết", "còn bao nhiêu", "remain"), "get_inventory_summary"),
        (("offline", "online", "status", "ngoại tuyến", "mất kết nối"), "get_machine_status"),
        (("fail", "failed", "transaction", "dispense", "thất bại", "lỗi bán"), "get_recent_transactions"),
        (("alert", "alarm", "cảnh báo", "unresolved"), "get_active_alerts"),
        (("predict", "jam", "kẹt", "ai", "fault"), "get_ai_predictions"),
        (("today", "summary", "tóm tắt", "hôm nay", "maintenance"), "get_machine_status"),
    ]
    selected = [tool for words, tool in rules if any(word in text for word in words)]
    if "summary" in text or "tóm tắt" in text or "hôm nay" in text:
        selected.extend(["get_inventory_summary", "get_active_alerts", "get_recent_transactions"])
    if not selected:
        selected = ["get_machine_status", "get_inventory_summary", "get_active_alerts"]
    return allowlisted(list(dict.fromkeys(selected)))


def render_summary(data: dict, language: str = "en") -> str:
    if language == "vi":
        return _render_summary_vi(data)
    lines: list[str] = []
    machines = data.get("get_machine_status", {}).get("machines", [])
    for machine in machines:
        lines.append(f"Machine {machine['machine_code']} is {machine['status']}.")
    inventory = data.get("get_inventory_summary", {})
    if "total_units" in inventory:
        lines.append(f"Tracked stock is {inventory['total_units']} units.")
    low = inventory.get("low_stock", [])
    if "low_stock" in inventory:
        if not low:
            lines.append("No enabled slot is below its low-stock threshold.")
        else:
            for slot in low:
                lines.append(
                    f"Slot {slot['machine_code']}/{slot['slot_code']} has {slot['current_stock']} remaining "
                    f"(threshold {slot['low_stock_threshold']})."
                )
    alerts = data.get("get_active_alerts", {}).get("alerts")
    if alerts is not None:
        lines.append(f"Unresolved alerts: {len(alerts)}.")
    transactions = data.get("get_recent_transactions", {}).get("transactions", [])
    failures = [item for item in transactions if item["status"] in {"FAILED", "TIMEOUT", "UNKNOWN"}]
    if failures:
        latest = failures[0]
        lines.append(
            f"Latest problem transaction {latest['transaction_code']} on {latest['slot_code']} is {latest['status']}."
        )
    predictions = data.get("get_ai_predictions", {}).get("predictions", [])
    if predictions:
        latest = predictions[0]
        lines.append(
            f"Latest recorded prediction is {latest['prediction']} from {latest['source']} "
            f"(confidence {latest['confidence']})."
        )
    if not lines:
        lines.append("No matching operational records were found.")
    lines.append("Figures above come from the gateway database.")
    return " ".join(lines)


def _render_summary_vi(data: dict) -> str:
    statuses = {"ONLINE": "trực tuyến", "OFFLINE": "ngoại tuyến", "MAINTENANCE": "bảo trì", "ERROR": "lỗi", "FAILED": "thất bại", "TIMEOUT": "hết thời gian chờ", "UNKNOWN": "chưa xác định"}
    lines = []
    for machine in data.get("get_machine_status", {}).get("machines", []):
        status = statuses.get(machine["status"], machine["status"])
        lines.append(f"Máy {machine['machine_code']} đang {status}.")
    inventory = data.get("get_inventory_summary", {})
    if "total_units" in inventory:
        lines.append(f"Tổng tồn kho đang theo dõi: {inventory['total_units']} sản phẩm.")
    if "low_stock" in inventory:
        if not inventory["low_stock"]:
            lines.append("Không có ngăn đang sử dụng nào dưới ngưỡng tồn kho.")
        for slot in inventory["low_stock"]:
            lines.append(f"Ngăn {slot['machine_code']}/{slot['slot_code']} còn {slot['current_stock']} sản phẩm (ngưỡng {slot['low_stock_threshold']}).")
    alerts = data.get("get_active_alerts", {}).get("alerts")
    if alerts is not None:
        lines.append(f"Cảnh báo chưa xử lý: {len(alerts)}.")
    failures = [item for item in data.get("get_recent_transactions", {}).get("transactions", []) if item["status"] in {"FAILED", "TIMEOUT", "UNKNOWN"}]
    if failures:
        latest = failures[0]
        lines.append(f"Giao dịch có vấn đề gần nhất {latest['transaction_code']} ở ngăn {latest['slot_code']}: {statuses[latest['status']]}.")
    predictions = data.get("get_ai_predictions", {}).get("predictions", [])
    if predictions:
        latest = predictions[0]
        lines.append(f"Dự đoán gần nhất: {latest['prediction']}, nguồn {latest['source']} (độ tin cậy {latest['confidence']}).")
    if not lines:
        lines.append("Không tìm thấy bản ghi vận hành phù hợp.")
    lines.append("Số liệu trên lấy từ cơ sở dữ liệu gateway.")
    return " ".join(lines)


def parse_tool_choice(raw: str) -> list[str] | None:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            payload = json.loads(raw[start : end + 1])
        except json.JSONDecodeError:
            return None
    tools = payload.get("tools") if isinstance(payload, dict) else None
    if not isinstance(tools, list):
        return None
    return allowlisted([str(item) for item in tools])


async def count_transactions(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.count()).select_from(DispenseTransaction)) or 0)
