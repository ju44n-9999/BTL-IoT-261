"""Sandbox bank-transfer checkout. No bank APIs or real money are involved."""
import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.integrations.mqtt.topics import command_topic
from app.integrations.transport import hub
from app.models import Device, DispenseTransaction, Machine, OrderDisplayMessage, Product, PurchaseOrder, SandboxTransfer, Slot
from app.repositories.store import get_machine, maybe_for_update
from app.services.audit_service import write_audit
from app.services.product_facts import facts_hash
from app.services.events import emit
from app.utils.time import ensure_utc, utcnow


def require_sandbox() -> None:
    settings = get_settings()
    if settings.payment_mode != "sandbox" or settings.environment == "production":
        raise AppError("PAYMENT_SANDBOX_DISABLED", "Sandbox payments are disabled", 503)


def reservation_filter():
    return or_(
        and_(PurchaseOrder.status == "WAITING_PAYMENT", PurchaseOrder.expires_at > utcnow()),
        PurchaseOrder.status.in_(["PAID", "DISPENSING"]),
        and_(PurchaseOrder.status == "REVIEW_REQUIRED", PurchaseOrder.dispense_transaction_id.is_not(None)),
    )


async def reserved_units(session: AsyncSession, slot_id, exclude_order_id=None) -> int:
    query = select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.slot_id == slot_id, reservation_filter())
    if exclude_order_id is not None:
        query = query.where(PurchaseOrder.id != exclude_order_id)
    return int(await session.scalar(query) or 0)


async def get_order(session: AsyncSession, order_id: uuid.UUID) -> PurchaseOrder:
    order = await session.get(PurchaseOrder, order_id)
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Order not found", 404)
    return order


async def lock_order(session: AsyncSession, order_id: uuid.UUID) -> PurchaseOrder:
    order = await get_order(session, order_id)
    # All checkout and dispense paths lock machine -> slot -> order.
    await session.scalar(maybe_for_update(session, select(Machine).where(Machine.id == order.machine_id)))
    await session.scalar(maybe_for_update(session, select(Slot).where(Slot.id == order.slot_id)))
    return await session.scalar(maybe_for_update(session, select(PurchaseOrder).where(PurchaseOrder.id == order.id)).execution_options(populate_existing=True))


async def order_view(session: AsyncSession, order: PurchaseOrder) -> dict:
    machine = await session.get(Machine, order.machine_id)
    slot = await session.get(Slot, order.slot_id)
    tx = await session.get(DispenseTransaction, order.dispense_transaction_id) if order.dispense_transaction_id else None
    return {
        "id": order.id, "code": order.code, "sandbox": True, "method": order.method,
        "machine_id": machine.machine_code, "slot_code": slot.slot_code,
        "product_name": order.product_name, "amount": int(order.amount), "currency": order.currency,
        "reference": order.reference, "qr_text": order.qr_text,
        "qr_svg_url": f"/api/v1/orders/{order.id}/qr.svg",
        "status": order.status, "payment_status": order.payment_status, "refund_status": order.refund_status,
        "dispense_transaction_id": order.dispense_transaction_id, "dispense_status": tx.status if tx else None,
        "dispense_failure_reason": tx.failure_reason if tx else None,
        "revision": order.revision, "expires_at": order.expires_at, "created_at": order.created_at,
    }


async def queue_display(session: AsyncSession, order: PurchaseOrder, *, initial=False) -> None:
    if not initial:
        order.revision += 1
    view = await order_view(session, order)
    action = "DISPLAY_PAYMENT_QR" if order.status == "WAITING_PAYMENT" else "PAYMENT_STATUS"
    payload = {
        "schema_version": 1, "message_id": str(uuid.uuid4()), "action": action,
        "machine_id": view["machine_id"], "order_id": str(order.id), "order_code": order.code,
        "revision": order.revision, "sandbox": True, "payment_method": "BANK_TRANSFER",
        "amount": int(order.amount), "currency": "VND", "reference": order.reference,
        "status": order.status, "payment_status": order.payment_status, "refund_status": order.refund_status,
        "dispense_status": view["dispense_status"], "dispense_failure_reason": view["dispense_failure_reason"], "expires_at": ensure_utc(order.expires_at).isoformat(),
        "show_qr": action == "DISPLAY_PAYMENT_QR", "issued_at": utcnow().isoformat(),
    }
    if payload["show_qr"]:
        payload["qr_text"] = order.qr_text
        payload["notice"] = "SANDBOX - NO REAL MONEY"
    session.add(OrderDisplayMessage(order_id=order.id, revision=order.revision,
        topic=command_topic(view["machine_id"]), payload=payload))


async def expire_order(session: AsyncSession, order: PurchaseOrder) -> bool:
    if order.status == "WAITING_PAYMENT" and ensure_utc(order.expires_at) <= utcnow():
        order.status = "EXPIRED"
        await queue_display(session, order)
        return True
    return False


async def create_order(session: AsyncSession, *, machine_ref: str, slot_code: str, request_id: str, actor: str, expected_price=None, expected_product_id=None, expected_product_facts_hash=None) -> PurchaseOrder:
    require_sandbox()
    machine = await get_machine(session, machine_ref)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    machine = await session.scalar(maybe_for_update(session, select(Machine).where(Machine.id == machine.id)).execution_options(populate_existing=True))
    existing = await session.scalar(select(PurchaseOrder).where(PurchaseOrder.request_id == request_id))
    if existing:
        slot = await session.get(Slot, existing.slot_id)
        if existing.machine_id != machine.id or slot.slot_code != slot_code:
            raise AppError("ORDER_REQUEST_CONFLICT", "Request ID belongs to another checkout", 409)
        await expire_order(session, existing)
        return existing
    if machine.status != "ONLINE" or machine.maintenance_mode:
        raise AppError("MACHINE_UNAVAILABLE", "Machine is unavailable for checkout", 409)
    active = (await session.scalars(select(PurchaseOrder).where(PurchaseOrder.machine_id == machine.id,
        PurchaseOrder.status.in_(["WAITING_PAYMENT", "PAID", "DISPENSING", "REVIEW_REQUIRED"])))).all()
    for order in active:
        await expire_order(session, order)
        if order.status in {"WAITING_PAYMENT", "PAID", "DISPENSING", "REVIEW_REQUIRED"}:
            raise AppError("CHECKOUT_BUSY", "This machine already has an active checkout", 409)
    await session.flush()
    slot = await session.scalar(maybe_for_update(session, select(Slot).where(Slot.machine_id == machine.id, Slot.slot_code == slot_code)))
    if slot is None:
        raise AppError("SLOT_NOT_FOUND", "Slot not found", 404)
    if not slot.is_enabled or slot.locked or slot.current_stock <= await reserved_units(session, slot.id):
        raise AppError("SLOT_UNAVAILABLE", "This slot has no available stock", 409)
    inflight = await session.scalar(select(DispenseTransaction.id).where(DispenseTransaction.slot_id == slot.id,
        DispenseTransaction.status.in_(["PENDING", "DISPATCHED", "IN_PROGRESS", "TIMEOUT", "UNKNOWN"])))
    if inflight:
        raise AppError("SLOT_BUSY", "A previous dispense must finish or be reconciled first", 409)
    product = await session.get(Product, slot.product_id) if slot.product_id else None
    if product is None or not product.is_active:
        raise AppError("PRODUCT_UNAVAILABLE", "Product is unavailable", 409)
    current_facts=facts_hash(product)
    if expected_product_id is not None and str(product.id)!=str(expected_product_id):
        raise AppError("PRODUCT_CHANGED", "Product changed; refresh recommendations before checkout", 409)
    if expected_product_facts_hash is not None and current_facts!=expected_product_facts_hash:
        raise AppError("PRODUCT_CHANGED", "Product facts changed; refresh recommendations before checkout", 409)
    amount = Decimal(str(product.price))
    if expected_price is not None and amount!=Decimal(str(expected_price)):
        raise AppError("PRICE_CHANGED", "Price changed; review the updated price before checkout", 409)
    if amount <= 0 or amount != amount.to_integral_value():
        raise AppError("INVALID_VND_PRICE", "Checkout requires a positive whole-VND price", 409)
    control = await session.scalar(select(Device.id).where(Device.machine_id == machine.id, Device.device_type == "CONTROL_NODE"))
    if control is None:
        raise AppError("NO_CONTROL_NODE", "Control node is not registered", 409)
    order_id = uuid.uuid4()
    code = f"SIM{order_id.hex[:20].upper()}"
    from app.services.sandbox_links import payment_link
    expires_at = utcnow() + timedelta(seconds=get_settings().payment_order_ttl_seconds)
    qr_text = payment_link(order_id, expires_at)
    order = PurchaseOrder(id=order_id, request_id=request_id, code=code, machine_id=machine.id,
        slot_id=slot.id, product_id=product.id, product_name=product.name, product_facts_hash=current_facts, amount=int(amount),
        currency="VND", method="BANK_TRANSFER", sandbox=True, reference=code, qr_text=qr_text,
        status="WAITING_PAYMENT", payment_status="UNPAID", refund_status="NONE", revision=1,
        expires_at=expires_at)
    session.add(order)
    await session.flush()
    await queue_display(session, order, initial=True)
    await write_audit(session, actor_label=actor, action="SANDBOX_ORDER_CREATED", entity_type="purchase_order", entity_id=str(order.id), detail={"amount": int(amount), "sandbox": True})
    return order


async def simulate_transfer(session: AsyncSession, order_id: uuid.UUID, data: dict, actor: str) -> SandboxTransfer:
    require_sandbox()
    order = await lock_order(session, order_id)
    existing = await session.scalar(select(SandboxTransfer).where(SandboxTransfer.transfer_id == data["transfer_id"]))
    if existing:
        if existing.order_id != order.id or int(existing.amount) != data["amount"] or existing.reference != data["reference"]:
            raise AppError("TRANSFER_CONFLICT", "Transfer ID was already used with different data", 409)
        return existing
    await expire_order(session, order)
    status = "MATCHED"
    if data["reference"] != order.reference:
        status = "REFERENCE_MISMATCH"
    elif data["amount"] != int(order.amount):
        status = "AMOUNT_MISMATCH"
    elif order.payment_status == "PAID":
        status = "DUPLICATE_PAYMENT"
    elif order.status != "WAITING_PAYMENT":
        status = "LATE"
        order.payment_status = "PAID"
        order.paid_at = utcnow()
        order.status = "REFUND_REQUIRED"
        order.refund_status = "REQUIRED"
        await queue_display(session, order)
    else:
        order.payment_status = "PAID"
        order.paid_at = utcnow()
        order.status = "PAID"
        await queue_display(session, order)
    transfer = SandboxTransfer(transfer_id=data["transfer_id"], order_id=order.id, amount=data["amount"],
        reference=data["reference"], status=status, requires_refund=status != "MATCHED")
    session.add(transfer)
    await write_audit(session, actor_label=actor, action="SANDBOX_TRANSFER_RECORDED", entity_type="purchase_order", entity_id=str(order.id), detail={"transfer_id": transfer.transfer_id, "status": status, "sandbox": True})
    await session.flush()
    return transfer


async def sync_order(session: AsyncSession, order: PurchaseOrder) -> None:
    if not order.dispense_transaction_id:
        if order.refund_status == "REQUIRED":
            transfers = (await session.scalars(select(SandboxTransfer).where(SandboxTransfer.order_id == order.id, SandboxTransfer.status == "MATCHED"))).all()
            for transfer in transfers:
                transfer.requires_refund = True
        return
    tx = await session.get(DispenseTransaction, order.dispense_transaction_id, populate_existing=True)
    if tx is None:
        return
    previous = order.status
    if tx.status == "SUCCESS":
        # A result arriving after a recorded refund needs review, never another motor command.
        order.status = "REVIEW_REQUIRED" if order.refund_status == "REFUNDED" else "COMPLETED"
        if order.refund_status != "REFUNDED":
            order.refund_status = "NONE"
    elif tx.status == "SIMULATED_SUCCESS":
        order.status = "SIMULATED_COMPLETED" if order.sandbox and order.payment_status == "PAID" and order.refund_status == "NONE" else "REVIEW_REQUIRED"
    elif tx.status in {"TIMEOUT", "UNKNOWN", "CANCELLED"} or (tx.status == "FAILED" and tx.failure_reason == "PUBLISH_FAILED"):
        order.status = "REVIEW_REQUIRED"
    elif tx.status == "FAILED":
        if order.refund_status != "REFUNDED":
            order.status = "REFUND_REQUIRED"
            order.refund_status = "REQUIRED"
            transfers = (await session.scalars(select(SandboxTransfer).where(SandboxTransfer.order_id == order.id, SandboxTransfer.status == "MATCHED"))).all()
            for transfer in transfers:
                transfer.requires_refund = True
    else:
        order.status = "DISPENSING"
    if previous != order.status:
        await queue_display(session, order)


async def fulfill_order(session: AsyncSession, order_id: uuid.UUID) -> PurchaseOrder:
    require_sandbox()
    order = await lock_order(session, order_id)
    if order.status != "PAID":
        await sync_order(session, order)
        return order
    slot = await session.get(Slot, order.slot_id, populate_existing=True)
    machine = await session.get(Machine, order.machine_id)
    product = await session.get(Product,order.product_id,populate_existing=True)
    if slot.product_id != order.product_id or product is None or not product.is_active or (order.product_facts_hash is not None and order.product_facts_hash!=facts_hash(product)):
        order.status, order.refund_status = "REFUND_REQUIRED", "REQUIRED"
        await queue_display(session, order)
        return order
    from app.services.dispense_service import request_dispense
    try:
        tx, _ = await request_dispense(session, machine_ref=machine.machine_code, slot_code=slot.slot_code,
            request_id=f"order_{order.id.hex}", source="BANK_TRANSFER", actor="sandbox-payment", payment_order_id=order.id)
        order.dispense_transaction_id = tx.id
        await sync_order(session, order)
    except AppError:
        # A committed command may already exist. Never retry a physical movement.
        tx = await session.scalar(select(DispenseTransaction).where(DispenseTransaction.request_id == f"order_{order.id.hex}"))
        if tx:
            order.dispense_transaction_id = tx.id
            await sync_order(session, order)
        else:
            order.status, order.refund_status = "REFUND_REQUIRED", "REQUIRED"
            await queue_display(session, order)
    return order


async def cancel_order(session: AsyncSession, order_id: uuid.UUID, actor: str) -> PurchaseOrder:
    order = await lock_order(session, order_id)
    await expire_order(session, order)
    if order.status == "CANCELLED":
        return order
    if order.status != "WAITING_PAYMENT":
        raise AppError("ORDER_NOT_CANCELLABLE", "Only an unpaid active checkout can be cancelled", 409)
    order.status = "CANCELLED"
    await queue_display(session, order)
    await write_audit(session, actor_label=actor, action="SANDBOX_ORDER_CANCELLED", entity_type="purchase_order", entity_id=str(order.id))
    return order


async def refund_transfer(session: AsyncSession, transfer_id: uuid.UUID, reference: str, actor: str) -> SandboxTransfer:
    require_sandbox()
    transfer = await session.get(SandboxTransfer, transfer_id)
    if transfer is None:
        raise AppError("TRANSFER_NOT_FOUND", "Transfer not found", 404)
    order = await lock_order(session, transfer.order_id)
    await session.refresh(transfer)
    await sync_order(session, order)
    if transfer.refunded_at:
        if transfer.refund_reference != reference:
            raise AppError("REFUND_CONFLICT", "This transfer already has a refund", 409)
        return transfer
    if transfer.status == "MATCHED" and order.status != "REFUND_REQUIRED":
        raise AppError("REFUND_REQUIRES_REVIEW", "Dispense must be conclusively failed before refunding", 409)
    if not transfer.requires_refund:
        raise AppError("REFUND_NOT_REQUIRED", "This transfer does not require a refund", 409)
    used = await session.scalar(select(SandboxTransfer.id).where(SandboxTransfer.refund_reference == reference))
    if used:
        raise AppError("REFUND_CONFLICT", "Refund reference already exists", 409)
    transfer.refund_reference, transfer.refunded_at = reference, utcnow()
    transfer.requires_refund = False
    if transfer.status in {"MATCHED", "LATE"}:
        order.status, order.refund_status = "REFUNDED", "REFUNDED"
        await queue_display(session, order)
    await write_audit(session, actor_label=actor, action="SANDBOX_REFUND_RECORDED", entity_type="sandbox_transfer", entity_id=str(transfer.id), detail={"refund_reference": reference, "sandbox": True})
    return transfer


async def process_orders(session: AsyncSession) -> int:
    if get_settings().payment_mode != "sandbox" or get_settings().environment == "production":
        return 0
    ids = (await session.scalars(select(PurchaseOrder.id).where(PurchaseOrder.status.in_(
        ["WAITING_PAYMENT", "PAID", "DISPENSING", "REVIEW_REQUIRED", "REFUND_REQUIRED", "REFUNDED"])).order_by(PurchaseOrder.updated_at).limit(100))).all()
    for order_id in ids:
        order = await lock_order(session, order_id)
        await expire_order(session, order)
        if order.status == "PAID":
            await fulfill_order(session, order.id)
        else:
            await sync_order(session, order)
        order.updated_at = utcnow()
        await session.commit()
    return len(ids)


async def publish_display_messages(session: AsyncSession, order_id: uuid.UUID | None = None) -> int:
    query = select(OrderDisplayMessage).where(OrderDisplayMessage.status == "PENDING", OrderDisplayMessage.next_attempt_at <= utcnow()).order_by(OrderDisplayMessage.created_at).limit(50)
    if order_id is not None:
        query = query.where(OrderDisplayMessage.order_id == order_id)
    if session.bind.dialect.name != "sqlite":
        query = query.with_for_update(skip_locked=True)
    rows = (await session.scalars(query)).all()
    sent = 0
    events = []
    for message in rows:
        order = await session.get(PurchaseOrder, message.order_id, populate_existing=True)
        if message.revision != order.revision or (message.payload["show_qr"] and ensure_utc(order.expires_at) <= utcnow()):
            message.status = "SKIPPED"
            continue
        try:
            await hub.impl.publish(message.topic, message.payload, qos=1, retain=False)
            message.status = "SENT"
            sent += 1
            events.append(message.payload)
        except Exception:
            message.attempts += 1
            message.next_attempt_at = utcnow() + timedelta(seconds=min(60, 2 ** min(message.attempts, 6)))
    await session.commit()
    for payload in events:
        emit(payload["machine_id"], "payment.order_updated", {key: payload[key] for key in
            ["order_id", "status", "payment_status", "refund_status", "revision", "sandbox"]})
    return sent
