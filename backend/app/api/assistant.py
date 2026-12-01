import uuid
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict
from datetime import datetime
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import assistant_limiter
from app.integrations.ollama.client import get_ollama_client
from app.models import ChatSession, User
from app.schemas.dto import ChatIn, ChatOut
from app.services.assistant_service import answer
from app.services import chat_history

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/chat", response_model=ChatOut)
async def chat(
    body: ChatIn,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("OPERATOR")),
) -> ChatOut:
    settings = get_settings()
    host = request.client.host if request.client else "unknown"
    assistant_limiter.check(f"{host}:{user.id}", settings.assistant_rate_limit, settings.assistant_rate_window_seconds)
    await chat_history.lock_user(session, user.id)
    if body.session_id:
        conversation = await chat_history.owned_session(session, body.session_id, user.id)
        history = await chat_history.model_history(session, conversation.id)
    else:
        conversation = await chat_history.create_session(session, user.id)
        history = [item.model_dump() for item in body.history]
    result = await answer(
        session,
        username=user.username,
        user_id=user.id,
        message=body.message,
        machine_ref=body.machine_id,
        history=history,
        requested_tools=body.tools,
        ollama=get_ollama_client(),
        language=body.language,
    )
    await chat_history.save_exchange(session, conversation, body.message, result.answer, result.ollama_status)
    await session.commit()
    return ChatOut(
        answer=result.answer,
        grounded=result.grounded,
        ollama_status=result.ollama_status,
        tools_used=result.tools_used,
        data=result.data,
        advisory_only=True,
        session_id=conversation.id,
    )


@router.get("/health")
async def health(user: User = Depends(require_roles("VIEWER", "OPERATOR"))) -> dict:
    del user
    report = await get_ollama_client().health()
    return {"status": report.status, "model": report.model, "detail": report.detail}


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    sequence: int
    role: str
    content: str
    ollama_status: str | None
    created_at: datetime


class SessionDetail(SessionOut):
    messages: list[MessageOut]


@router.get("/sessions", response_model=list[SessionOut])
async def sessions(session: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await chat_history.list_sessions(session, user.id)


@router.post("/sessions", response_model=SessionOut, status_code=201)
async def new_session(session: AsyncSession = Depends(get_db), user: User = Depends(require_roles("OPERATOR"))):
    conversation = await chat_history.create_session(session, user.id)
    await session.commit()
    return conversation


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def session_detail(session_id: uuid.UUID, session: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    conversation = await chat_history.owned_session(session, session_id, user.id)
    return SessionDetail(**SessionOut.model_validate(conversation).model_dump(),
        messages=[MessageOut.model_validate(message) for message in await chat_history.messages(session, conversation.id)])


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: uuid.UUID, session: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await chat_history.lock_user(session, user.id)
    await chat_history.owned_session(session, session_id, user.id)
    await session.execute(delete(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id))
    await session.commit()
    return Response(status_code=204)
