import asyncio

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.core.logging import get_logger
from app.integrations.coreiot.connector import get_connector
from app.integrations.coreiot.mapping import to_coreiot
from app.models import SyncOutbox
from app.services.dispense_service import reconcile_timeouts
from app.services.gateway_service import mark_stale_devices
from app.utils.time import utcnow

log = get_logger("workers")


async def sync_outbox_once(connector=None) -> int:
    connector = connector if connector is not None else get_connector()
    if not getattr(connector, "enabled", False) or connector.status() != "connected":
        return 0
    settings = get_settings()
    maker = get_sessionmaker()
    sent = 0
    async with maker() as session:
        rows = (
            await session.scalars(
                select(SyncOutbox)
                .where(SyncOutbox.status == "PENDING")
                .order_by(SyncOutbox.created_at)
                .limit(settings.outbox_batch_size)
            )
        ).all()
        for row in rows:
            try:
                await connector.publish(to_coreiot(row.payload))
            except Exception as exc:
                row.attempts += 1
                row.last_error = str(exc)[:500]
                if row.attempts >= settings.outbox_max_attempts:
                    row.status = "FAILED"
                continue
            row.status = "SENT"
            row.sent_at = utcnow()
            sent += 1
        await session.commit()
    return sent


async def timeout_once() -> int:
    maker = get_sessionmaker()
    async with maker() as session:
        changed = await reconcile_timeouts(session)
        await session.commit()
        return changed


async def heartbeat_once() -> int:
    maker = get_sessionmaker()
    async with maker() as session:
        changed = await mark_stale_devices(session)
        await session.commit()
        return changed


async def payments_once() -> int:
    from app.services.payment_service import process_orders, publish_display_messages
    maker = get_sessionmaker()
    async with maker() as session:
        changed = await process_orders(session)
        await session.commit()
        if get_settings().payment_mode == "sandbox" and get_settings().environment != "production":
            await publish_display_messages(session)
        return changed


async def _loop(name: str, interval: float, func) -> None:
    while True:
        try:
            await func()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("worker failed", extra={"fields": {"event_type": "worker_failed", "worker": name}})
        await asyncio.sleep(interval)


def start_workers() -> list[asyncio.Task]:
    return [
        asyncio.create_task(_loop("command-timeout", 2, timeout_once), name="command-timeout"),
        asyncio.create_task(_loop("heartbeat", 5, heartbeat_once), name="heartbeat"),
        asyncio.create_task(_loop("outbox", 2, sync_outbox_once), name="outbox"),
        asyncio.create_task(_loop("payments", 2, payments_once), name="payments"),
    ]


async def stop_workers(tasks: list[asyncio.Task]) -> None:
    for task in tasks:
        task.cancel()
    for task in tasks:
        try:
            await task
        except asyncio.CancelledError:
            pass
