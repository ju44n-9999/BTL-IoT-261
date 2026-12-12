import asyncio

from app.core.config import get_settings
from app.core.database import get_sessionmaker, sqlite_write_guard
from app.core.logging import get_logger
from app.services.gateway_service import handle_message
from app.services.prediction_service import analyze_transaction
from app.services.dispense_service import publish_result_ack

log = get_logger("mqtt")


async def process_message(topic: str, payload: dict) -> None:
    maker = get_sessionmaker()
    outcome = None
    async with sqlite_write_guard():
        async with maker() as session:
            try:
                outcome = await handle_message(session, topic, payload)
                await session.commit()
            except Exception:
                await session.rollback()
                raise
    # Only confirm receipt after all state, inventory and payment writes committed.
    if outcome and outcome.result_command_id and outcome.machine_code:
        await publish_result_ack(outcome.machine_code, outcome.result_command_id)
    if outcome and outcome.analyze and outcome.transaction_id and get_settings().ai_auto_analyze:
        asyncio.create_task(_analyze(outcome.transaction_id), name=f"analyze-{outcome.transaction_id}")


async def _analyze(transaction_id) -> None:
    maker = get_sessionmaker()
    async with maker() as session:
        try:
            await analyze_transaction(session, transaction_id)
            await session.commit()
        except Exception:
            await session.rollback()
            log.exception("background analysis failed")
