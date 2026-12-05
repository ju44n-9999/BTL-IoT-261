import uuid
from contextlib import asynccontextmanager
from io import BytesIO
from xml.etree import ElementTree

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_admin, require_roles
from app.core.database import get_db
from app.core.exceptions import AppError
from app.models import PurchaseOrder, SandboxTransfer, User
from app.schemas.dto import Page
from app.schemas.payments import OrderIn, OrderOut, RefundIn, TransferIn, TransferOut
from app.services import payment_service as service
from app.repositories.store import get_machine

router = APIRouter(tags=["sandbox bank-transfer payments"], dependencies=[Depends(service.require_sandbox)])


@asynccontextmanager
async def transaction(session):
    try:
        yield
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AppError("PAYMENT_CONFLICT", "An order, transfer or refund reference already exists", 409) from exc


@router.post("/orders", response_model=OrderOut, status_code=201)
async def create(body: OrderIn, session: AsyncSession = Depends(get_db), user: User = Depends(require_roles("ADMIN"))):
    async with transaction(session):
        order = await service.create_order(session, machine_ref=body.machine_id, slot_code=body.slot_code,
            request_id=body.request_id, actor=user.username, expected_price=body.expected_price, expected_product_id=body.expected_product_id, expected_product_facts_hash=body.expected_product_facts_hash)
    await service.publish_display_messages(session, order.id)
    return await service.order_view(session, order)


@router.get("/orders", response_model=Page)
async def orders(machine_id: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    query = select(PurchaseOrder)
    if machine_id:
        machine = await get_machine(session, machine_id)
        if machine is None:
            raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
        query = query.where(PurchaseOrder.machine_id == machine.id)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (await session.scalars(query.order_by(PurchaseOrder.created_at.desc()).offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=[await service.order_view(session, row) for row in rows], total=total, page=page, page_size=page_size)


@router.get("/orders/{order_id}", response_model=OrderOut)
async def detail(order_id: uuid.UUID, session: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    order = await service.lock_order(session, order_id)
    await service.expire_order(session, order)
    await service.sync_order(session, order)
    return await service.order_view(session, order)


@router.get("/orders/{order_id}/qr.svg", response_class=Response)
async def qr(order_id: uuid.UUID, session: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    order = await service.lock_order(session, order_id)
    await service.expire_order(session, order)
    if order.status != "WAITING_PAYMENT":
        raise AppError("ORDER_QR_INACTIVE", "This checkout QR is no longer active", 409)
    image = qrcode.make(order.qr_text, image_factory=qrcode.image.svg.SvgPathFillImage, border=4)
    output = BytesIO()
    image.save(output)
    root = ElementTree.fromstring(output.getvalue())
    _, _, width, height = map(float, root.attrib["viewBox"].split())
    root.set("viewBox", f"0 0 {width} {height + 10}")
    root.set("height", f"{height + 10}mm")
    label = ElementTree.SubElement(root, "{http://www.w3.org/2000/svg}text", {
        "x": str(width / 2), "y": str(height + 5), "text-anchor": "middle", "font-size": "2.5", "fill": "black",
    })
    label.text = "SANDBOX - NO REAL PAYMENT"
    return Response(ElementTree.tostring(root), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
async def cancel(order_id: uuid.UUID, session: AsyncSession = Depends(get_db), user: User = Depends(require_roles("ADMIN"))):
    async with transaction(session):
        order = await service.cancel_order(session, order_id, user.username)
    await service.publish_display_messages(session, order.id)
    return await service.order_view(session, order)


@router.post("/orders/{order_id}/display", response_model=OrderOut)
async def display(order_id: uuid.UUID, session: AsyncSession = Depends(get_db), _: User = Depends(require_roles("ADMIN"))):
    async with transaction(session):
        order = await service.lock_order(session, order_id)
        await service.expire_order(session, order)
        await service.queue_display(session, order)
    await service.publish_display_messages(session, order.id)
    return await service.order_view(session, order)


@router.post("/payments/sandbox/orders/{order_id}/transfers", response_model=TransferOut)
async def simulate(order_id: uuid.UUID, body: TransferIn, session: AsyncSession = Depends(get_db), user: User = Depends(require_roles("ADMIN"))):
    async with transaction(session):
        transfer = await service.simulate_transfer(session, order_id, body.model_dump(), user.username)
    # Payment is durable before motor dispatch. The worker recovers this step after a crash.
    async with transaction(session):
        await service.fulfill_order(session, order_id)
    await service.publish_display_messages(session, order_id)
    return TransferOut.model_validate(transfer)


@router.get("/payments/sandbox/orders/{order_id}/transfers", response_model=list[TransferOut])
async def transfers(order_id: uuid.UUID, session: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    await service.get_order(session, order_id)
    return (await session.scalars(select(SandboxTransfer).where(SandboxTransfer.order_id == order_id).order_by(SandboxTransfer.created_at))).all()


@router.post("/payments/sandbox/transfers/{transfer_id}/refund", response_model=TransferOut)
async def refund(transfer_id: uuid.UUID, body: RefundIn, session: AsyncSession = Depends(get_db), user: User = Depends(require_admin)):
    async with transaction(session):
        transfer = await service.refund_transfer(session, transfer_id, body.refund_reference, user.username)
    await service.publish_display_messages(session, transfer.order_id)
    return transfer
