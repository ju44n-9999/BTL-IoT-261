from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models import Product, Slot
from app.services.audit_service import write_audit
from app.utils.pagination import page_window
from app.utils.time import utcnow


def _money(value: float) -> Decimal:
    return Decimal(str(round(float(value), 2)))


async def list_products(
    session: AsyncSession, page: int, page_size: int, include_inactive: bool
) -> tuple[list[Product], int]:
    page, page_size, offset = page_window(page, page_size)
    statement = select(Product)
    counter = select(func.count()).select_from(Product)
    if not include_inactive:
        statement = statement.where(Product.is_active.is_(True))
        counter = counter.where(Product.is_active.is_(True))
    total = int(await session.scalar(counter) or 0)
    rows = (await session.scalars(statement.order_by(Product.sku).offset(offset).limit(page_size))).all()
    return list(rows), total


async def create_product(session: AsyncSession, data: dict, actor: str, actor_user_id=None) -> Product:
    existing = await session.scalar(select(Product).where(Product.sku == data["sku"]))
    if existing is not None:
        raise AppError("PRODUCT_EXISTS", "SKU already exists", 409)
    product = Product(
        sku=data["sku"],
        name=data["name"],
        description=data.get("description"),
        price=_money(data["price"]),
        image_url=data.get("image_url"),
        is_active=True,
        **{key: data.get(key) for key in ("category","volume_ml","sugar_g","caffeine_mg","ingredients","attributes_source")},
        attributes_verified=bool(data.get("attributes_verified",False)),
    )
    if product.attributes_verified and not (product.attributes_source or "").strip():
        raise AppError("PRODUCT_SOURCE_REQUIRED", "Provide the label/source before verifying product facts", 422)
    session.add(product)
    await session.flush()
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="PRODUCT_CREATED",
        entity_type="product",
        entity_id=str(product.id),
        detail={"sku": product.sku},
    )
    return product


async def get_product(session: AsyncSession, product_id) -> Product:
    product = await session.get(Product, product_id)
    if product is None:
        raise AppError("PRODUCT_NOT_FOUND", "Product not found", 404)
    return product


async def update_product(session: AsyncSession, product_id, changes: dict, actor: str, actor_user_id=None) -> Product:
    product = await get_product(session, product_id)
    for field in ("name", "description", "image_url", "is_active"):
        if field in changes and changes[field] is not None:
            setattr(product, field, changes[field])
    if "price" in changes and changes["price"] is not None:
        product.price = _money(changes["price"])
    fact_fields=("category","volume_ml","sugar_g","caffeine_mg","ingredients","attributes_source")
    for field in fact_fields:
        if field in changes: setattr(product,field,changes[field])
    # Editing facts invalidates prior verification unless explicitly reviewed in this request.
    if any(field in changes for field in fact_fields):product.attributes_verified=False
    if "attributes_verified" in changes:product.attributes_verified=bool(changes["attributes_verified"])
    if product.attributes_verified and not (product.attributes_source or "").strip():
        raise AppError("PRODUCT_SOURCE_REQUIRED", "Provide the label/source before verifying product facts", 422)
    product.updated_at = utcnow()
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="PRODUCT_UPDATED",
        entity_type="product",
        entity_id=str(product.id),
    )
    return product


async def delete_product(session: AsyncSession, product_id, actor: str, actor_user_id=None) -> None:
    product = await get_product(session, product_id)
    product.is_active = False
    product.updated_at = utcnow()
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="PRODUCT_DEACTIVATED",
        entity_type="product",
        entity_id=str(product.id),
    )
