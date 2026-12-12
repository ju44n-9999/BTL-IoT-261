"""Camera-scannable, order-scoped sandbox confirmation."""
import hashlib
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.payments import transaction
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.rate_limit import RateLimiter
from app.services import payment_service as service
from app.services.sandbox_links import order_from_token

router=APIRouter(prefix='/sandbox-payment',tags=['sandbox mobile payment'],dependencies=[Depends(service.require_sandbox)])
limiter=RateLimiter()

class LinkIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    token:str=Field(min_length=1,max_length=1500)

async def load(body,session):
    limiter.check(hashlib.sha256(body.token.encode()).hexdigest(),60,60)
    order=await service.lock_order(session,order_from_token(body.token))
    await service.expire_order(session,order)
    await service.sync_order(session,order)
    return order

async def view(session,order):
    data=await service.order_view(session,order)
    return {key:data[key] for key in ('product_name','amount','currency','reference','machine_id','slot_code','status','payment_status','expires_at','dispense_status','dispense_failure_reason')}

@router.post('/preview')
async def preview(body:LinkIn,session:AsyncSession=Depends(get_db)):
    async with transaction(session):order=await load(body,session)
    return await view(session,order)

@router.post('/confirm')
async def confirm(body:LinkIn,session:AsyncSession=Depends(get_db)):
    newly_paid=False
    async with transaction(session):
        order=await load(body,session)
        if order.payment_status!='PAID' and order.status=='WAITING_PAYMENT':
            order_from_token(body.token,require_active=True)
            await service.simulate_transfer(session,order.id,{'transfer_id':'shop_'+order.id.hex,'amount':int(order.amount),'reference':order.reference},'sandbox-qr')
            newly_paid=True
    if order.payment_status!='PAID':
        raise AppError('PAYMENT_LINK_INACTIVE','This order is expired or cancelled',409)
    if newly_paid:
        async with transaction(session):await service.fulfill_order(session,order.id)
    return await view(session,await service.get_order(session,order.id))
