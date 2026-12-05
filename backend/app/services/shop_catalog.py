"""Customer-safe catalog, shared by browsing and the recommendation validator."""
from decimal import Decimal
from app.services.product_facts import facts_hash
from sqlalchemy import select,or_,and_
from app.models import Machine,Slot,Product,PurchaseOrder
from app.repositories.store import get_machine
from app.services.payment_service import reserved_units
from app.core.exceptions import AppError
from app.core.config import get_settings
from app.utils.time import utcnow,ensure_utc

async def catalog(session,machine_ref=None):
    query=select(Machine,Slot,Product).join(Slot,Slot.machine_id==Machine.id).join(Product,Product.id==Slot.product_id).where(Slot.is_enabled.is_(True),Product.is_active.is_(True))
    if machine_ref:
        machine=await get_machine(session,machine_ref)
        if machine is None:raise AppError("MACHINE_NOT_FOUND","Machine not found",404)
        query=query.where(Machine.id==machine.id)
    rows=(await session.execute(query.order_by(Machine.machine_code,Slot.slot_code).limit(200).execution_options(populate_existing=True))).all()
    result=[];now=utcnow()
    machine_ids=list({m.id for m,_,_ in rows})
    busy_query = select(PurchaseOrder.machine_id).where(
        PurchaseOrder.machine_id.in_(machine_ids),
        or_(
            and_(PurchaseOrder.status == "WAITING_PAYMENT", PurchaseOrder.expires_at > now),
            PurchaseOrder.status.in_(["PAID", "DISPENSING", "REVIEW_REQUIRED"]),
        ),
    )
    busy = set(await session.scalars(busy_query)) if machine_ids else set()

    for m,s,p in rows:
        reserved=await reserved_units(session,s.id)
        available=m.id not in busy and Decimal(str(p.price))>0 and Decimal(str(p.price))==Decimal(str(p.price)).to_integral_value() and m.status=="ONLINE" and not m.maintenance_mode and not s.locked and s.current_stock>reserved
        if m.last_seen_at and (now-ensure_utc(m.last_seen_at)).total_seconds()>get_settings().heartbeat_timeout_seconds:available=False
        result.append({"id":str(s.id),"machine_id":m.machine_code,"machine_name":m.name,"slot_code":s.slot_code,"product_id":str(p.id),"product_facts_hash":facts_hash(p),"product_name":p.name,"sku":p.sku,"price":float(p.price),"currency":"VND","available":available,
            "category":p.category,"volume_ml":p.volume_ml,"sugar_g":float(p.sugar_g) if p.sugar_g is not None else None,"caffeine_mg":float(p.caffeine_mg) if p.caffeine_mg is not None else None,"ingredients":p.ingredients,"attributes_source":p.attributes_source,"attributes_verified":p.attributes_verified})
    return result
