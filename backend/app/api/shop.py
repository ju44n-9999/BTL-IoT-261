"""Customer checkout; sandbox only, isolated from operational APIs."""
import uuid
from io import BytesIO
import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import require_roles
from app.api.payments import transaction
from app.core.database import get_db
from app.core.exceptions import AppError
from app.models import Machine, Slot, Product, PurchaseOrder, User
from app.schemas.payments import OrderIn, OrderOut
from app.services import payment_service as service
router=APIRouter(prefix="/shop",tags=["customer shop"],dependencies=[Depends(service.require_sandbox)])
customer=require_roles("CUSTOMER")

async def owned(session, order_id, user):
    order=await service.get_order(session,order_id)
    if order.customer_id != user.id:
        raise AppError("ORDER_NOT_FOUND","Order not found",404)
    return order

@router.get("/catalog")
async def catalog(session: AsyncSession=Depends(get_db),user: User=Depends(customer)):
    rows=(await session.execute(select(Machine,Slot,Product).join(Slot,Slot.machine_id==Machine.id).join(Product,Product.id==Slot.product_id).where(Slot.is_enabled.is_(True),Product.is_active.is_(True)))).all()
    return [{"machine_id":m.machine_code,"machine_name":m.name,"slot_code":s.slot_code,"product_name":p.name,"sku":p.sku,"price":int(p.price),"available":m.status=="ONLINE" and not m.maintenance_mode and not s.locked and s.current_stock>0} for m,s,p in rows]

@router.post("/orders",response_model=OrderOut,status_code=201)
async def create(body: OrderIn,session: AsyncSession=Depends(get_db),user: User=Depends(customer)):
    # Namespace prevents another account from reusing a checkout request key.
    request_id="c_"+uuid.uuid5(user.id,body.request_id).hex
    async with transaction(session):
        order=await service.create_order(session,machine_ref=body.machine_id,slot_code=body.slot_code,request_id=request_id,actor=user.username)
        if order.customer_id not in (None,user.id):raise AppError("ORDER_NOT_FOUND","Order not found",404)
        order.customer_id=user.id
    view=await service.order_view(session,order);view["qr_svg_url"]=f"/api/v1/shop/orders/{order.id}/qr.svg"
    return view

@router.get("/orders",response_model=list[OrderOut])
async def history(session: AsyncSession=Depends(get_db),user: User=Depends(customer)):
    rows=(await session.scalars(select(PurchaseOrder).where(PurchaseOrder.customer_id==user.id).order_by(PurchaseOrder.created_at.desc()).limit(20))).all()
    return [await service.order_view(session,o) for o in rows]

@router.get("/orders/{order_id}",response_model=OrderOut)
async def detail(order_id: uuid.UUID,session: AsyncSession=Depends(get_db),user: User=Depends(customer)):
    await owned(session,order_id,user)
    async with transaction(session):
        order=await service.lock_order(session,order_id)
        await service.expire_order(session,order);await service.sync_order(session,order)
    view=await service.order_view(session,order);view["qr_svg_url"]=f"/api/v1/shop/orders/{order.id}/qr.svg"
    return view

@router.get("/orders/{order_id}/qr.svg")
async def qr(order_id: uuid.UUID,session: AsyncSession=Depends(get_db),user: User=Depends(customer)):
    await owned(session,order_id,user)
    async with transaction(session):
        order=await service.lock_order(session,order_id)
        await service.expire_order(session,order)
    if order.status!="WAITING_PAYMENT":raise AppError("ORDER_QR_INACTIVE","QR is no longer active",409)
    stream=BytesIO();qrcode.make(order.qr_text,image_factory=qrcode.image.svg.SvgPathImage).save(stream)
    return Response(stream.getvalue(),media_type="image/svg+xml",headers={"Cache-Control":"no-store"})

@router.post("/orders/{order_id}/sandbox-pay",response_model=OrderOut)
async def pay(order_id: uuid.UUID,session: AsyncSession=Depends(get_db),user: User=Depends(customer)):
    # Explicit simulator action, not a real bank confirmation or a client success flag.
    await owned(session,order_id,user)
    async with transaction(session):
        order=await service.lock_order(session,order_id)
        await service.simulate_transfer(session,order_id,{"transfer_id":"shop_"+order.id.hex,"amount":int(order.amount),"reference":order.reference,"method":"BANK_TRANSFER","currency":"VND"},user.username)
    async with transaction(session):await service.fulfill_order(session,order_id)
    return await service.order_view(session,await service.get_order(session,order_id))

@router.post("/orders/{order_id}/cancel",response_model=OrderOut)
async def cancel(order_id: uuid.UUID,session: AsyncSession=Depends(get_db),user: User=Depends(customer)):
    await owned(session,order_id,user)
    async with transaction(session):order=await service.cancel_order(session,order_id,user.username)
    return await service.order_view(session,order)
