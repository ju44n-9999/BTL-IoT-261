from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password, hash_secret
from app.models import Device, Machine, Product, Slot, User


async def seed_demo(session: AsyncSession | None = None, *, include_demo: bool = True) -> None:
    owns_session = session is None
    if session is None:
        from app.core.database import get_sessionmaker

        maker = get_sessionmaker()
        session = maker()
    assert session is not None
    try:
        await _seed(session, include_demo=include_demo)
        await session.commit()
    finally:
        if owns_session:
            await session.close()


async def _seed(session: AsyncSession, *, include_demo: bool = True) -> None:
    settings = get_settings()
    await _user(session, settings.admin_username, settings.admin_email, settings.admin_password, "ADMIN")

    await _user(session, settings.customer_username, settings.customer_email, settings.customer_password, "CUSTOMER")

    machine = await session.scalar(select(Machine).where(Machine.machine_code == "VENDO_01"))
    if machine is None:
        machine = Machine(
            machine_code="VENDO_01",
            name="VendoAI 01",
            location_label="",
            status="ONLINE" if include_demo else "OFFLINE",
            maintenance_mode=False,
            firmware_version="1.0.0" if include_demo else None,
        )
        session.add(machine)
        await session.flush()

    await _device(
        session,
        machine,
        "VENDO_01-SENSOR",
        "SENSOR_NODE",
        hash_secret(settings.device_token_sensor),
        include_demo=include_demo,
    )
    await _device(
        session,
        machine,
        "VENDO_01-CONTROL",
        "CONTROL_NODE",
        hash_secret(settings.device_token_control),
        include_demo=include_demo,
    )

    if not include_demo:
        return

    water = await _product(session, "WATER", "Water", "500 ml water", 10)
    coffee = await _product(session, "COFFEE", "Coffee", "Instant coffee", 15)
    snack = await _product(session, "SNACK", "Snack", "Packaged snack", 12)
    await _slot(session, machine, "A01", water, capacity=8, stock=6, threshold=2)
    await _slot(session, machine, "A02", coffee, capacity=8, stock=0, threshold=1)
    await _slot(session, machine, "A03", snack, capacity=8, stock=1, threshold=2)


async def _user(session: AsyncSession, username: str, email: str, password: str, role: str) -> None:
    existing = await session.scalar(select(User).where(User.username == username))
    if existing is None:
        session.add(User(username=username, email=email, password_hash=hash_password(password), role=role, is_active=True))
        await session.flush()


async def _device(session: AsyncSession, machine: Machine, code: str, device_type: str, token_hash: str, *, include_demo: bool = False) -> None:
    existing = await session.scalar(select(Device).where(Device.device_code == code))
    if existing is None:
        session.add(
            Device(
                machine_id=machine.id,
                device_code=code,
                device_type=device_type,
                connection_type="MQTT",
                firmware_version="1.0.0" if include_demo else None,
                auth_token_hash=token_hash,
                status="OFFLINE",
            )
        )
        await session.flush()
    elif existing.auth_token_hash != token_hash:
        existing.auth_token_hash = token_hash


async def _product(session: AsyncSession, sku: str, name: str, description: str, price: float) -> Product:
    existing = await session.scalar(select(Product).where(Product.sku == sku))
    if existing is not None:
        return existing
    product = Product(sku=sku, name=name, description=description, price=price, is_active=True)
    session.add(product)
    await session.flush()
    return product


async def _slot(session, machine: Machine, code: str, product: Product, capacity: int, stock: int, threshold: int) -> None:
    existing = await session.scalar(select(Slot).where(Slot.machine_id == machine.id, Slot.slot_code == code))
    if existing is None:
        session.add(
            Slot(
                machine_id=machine.id,
                slot_code=code,
                product_id=product.id,
                capacity=capacity,
                current_stock=stock,
                low_stock_threshold=threshold,
                is_enabled=True,
                locked=False,
            )
        )
        await session.flush()
