import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_admin, require_roles
from app.core.database import get_db
from app.models import User
from app.schemas.dto import Page, ProductIn, ProductOut, ProductPatch
from app.services import product_service

router = APIRouter(prefix="/products", tags=["products"])


def _out(product) -> ProductOut:
    return ProductOut(
        id=product.id,
        sku=product.sku,
        name=product.name,
        description=product.description,
        price=float(product.price),
        image_url=product.image_url,
        is_active=product.is_active,
    )


@router.get("", response_model=Page)
async def list_products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    include_inactive: bool = False,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Page:
    rows, total = await product_service.list_products(session, page, page_size, include_inactive)
    return Page(items=[_out(row) for row in rows], total=total, page=page, page_size=page_size)


@router.post("", response_model=ProductOut, status_code=201)
async def create_product(
    body: ProductIn,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
) -> ProductOut:
    product = await product_service.create_product(session, body.model_dump(), user.username, user.id)
    return _out(product)


@router.get("/{product_id}", response_model=ProductOut)
async def get_product(
    product_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> ProductOut:
    return _out(await product_service.get_product(session, product_id))


@router.patch("/{product_id}", response_model=ProductOut)
async def patch_product(
    product_id: uuid.UUID,
    body: ProductPatch,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
) -> ProductOut:
    product = await product_service.update_product(
        session, product_id, body.model_dump(exclude_unset=True), user.username, user.id
    )
    return _out(product)


@router.delete("/{product_id}", status_code=204)
async def delete_product(
    product_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
) -> Response:
    await product_service.delete_product(session, product_id, user.username, user.id)
    return Response(status_code=204)
