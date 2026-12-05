import uuid

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models import ChatMessage, ChatSession, User
from app.repositories.store import maybe_for_update
from app.utils.time import utcnow

SESSION_LIMIT = 10


async def lock_user(session: AsyncSession, user_id: uuid.UUID):
    # Serialize chat writes without locking the user row: audit/payment foreign
    # keys must remain usable while a slow model is answering.
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        key = int.from_bytes(user_id.bytes[:8], "big", signed=True) ^ 0x43484154
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        return
    await session.scalar(maybe_for_update(session, select(User).where(User.id == user_id)))


async def owned_session(session: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID) -> ChatSession:
    conversation = await session.scalar(select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id))
    if conversation is None:
        raise AppError("CHAT_SESSION_NOT_FOUND", "Conversation not found", 404)
    return conversation


async def list_sessions(session: AsyncSession, user_id: uuid.UUID) -> list[ChatSession]:
    return list((await session.scalars(select(ChatSession).where(ChatSession.user_id == user_id)
        .order_by(ChatSession.updated_at.desc(), ChatSession.created_at.desc(), ChatSession.id.desc()).limit(SESSION_LIMIT))).all())


async def prune_sessions(session: AsyncSession, user_id: uuid.UUID):
    await session.flush()
    old_ids = (await session.scalars(select(ChatSession.id).where(ChatSession.user_id == user_id)
        .order_by(ChatSession.updated_at.desc(), ChatSession.created_at.desc(), ChatSession.id.desc()).offset(SESSION_LIMIT))).all()
    if old_ids:
        await session.execute(delete(ChatSession).where(ChatSession.id.in_(old_ids)))


async def create_session(session: AsyncSession, user_id: uuid.UUID) -> ChatSession:
    await lock_user(session, user_id)
    conversation = ChatSession(user_id=user_id, title="", created_at=utcnow(), updated_at=utcnow())
    session.add(conversation)
    await prune_sessions(session, user_id)
    return conversation


async def messages(session: AsyncSession, session_id: uuid.UUID) -> list[ChatMessage]:
    return list((await session.scalars(select(ChatMessage).where(ChatMessage.session_id == session_id).order_by(ChatMessage.sequence))).all())


async def model_history(session: AsyncSession, session_id: uuid.UUID) -> list[dict]:
    recent = (await session.scalars(select(ChatMessage).where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.sequence.desc()).limit(8))).all()
    return [{"role": message.role, "content": message.content} for message in reversed(recent)]


async def save_exchange(session: AsyncSession, conversation: ChatSession, question: str, answer: str, ollama_status: str):
    sequence = int(await session.scalar(select(func.max(ChatMessage.sequence)).where(ChatMessage.session_id == conversation.id)) or 0)
    session.add_all([
        ChatMessage(session_id=conversation.id, sequence=sequence + 1, role="user", content=question),
        ChatMessage(session_id=conversation.id, sequence=sequence + 2, role="assistant", content=answer, ollama_status=ollama_status),
    ])
    if not conversation.title:
        conversation.title = " ".join(question.split())[:100]
    conversation.updated_at = utcnow()
    await prune_sessions(session, conversation.user_id)
