import asyncio
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.models import User
from app.repositories.store import get_machine
from app.services.events import bus

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/v1/machines/{machine_id}")
async def machine_events(websocket: WebSocket, machine_id: str, token: str = Query(...)) -> None:
    origin = websocket.headers.get("origin")
    allowed = set(get_settings().cors_origins_list())
    if origin and origin not in allowed:
        await websocket.close(code=4403)
        return
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
    except (AppError, ValueError):
        await websocket.close(code=4401)
        return
    maker = get_sessionmaker()
    async with maker() as session:
        user = await session.get(User, user_id)
        machine = await get_machine(session, machine_id)
        if user is None or not user.is_active or user.role == "CUSTOMER":
            await websocket.close(code=4401)
            return
        if machine is None:
            await websocket.close(code=4404)
            return
        machine_code = machine.machine_code
    await websocket.accept()
    queue = bus.subscribe(machine_code)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=20)
                await websocket.send_json(event)
            except asyncio.TimeoutError:
                await websocket.send_json({"event": "heartbeat", "machine_id": machine_code, "data": {}})
    except WebSocketDisconnect:
        return
    finally:
        bus.unsubscribe(machine_code, queue)
