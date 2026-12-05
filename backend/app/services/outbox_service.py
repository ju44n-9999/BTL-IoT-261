from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SyncOutbox


async def enqueue_sync(
    session: AsyncSession,
    *,
    aggregate_type: str,
    aggregate_id: str | None,
    machine_code: str,
    kind: str,
    data: dict,
) -> None:
    """Queue an upstream CoreIOT event.

    The row stores the internal event. Mapping to the platform payload happens
    at send time, so a later CoreIOT mapping fix applies to data buffered while
    the connector was offline or disabled.
    """
    session.add(
        SyncOutbox(
            destination="COREIOT",
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            payload={"kind": kind, "machine_code": machine_code, "data": data},
            status="PENDING",
            attempts=0,
        )
    )
