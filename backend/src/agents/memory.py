"""What the agent remembers about each user (Docs/PRD.md, "Memória").

    relevant_facts(db, settings, user_id, text)     the facts for the next answer
    save_fact(db, settings, user_id, content, ...)  remember one (the `remember` tool, the page)
    extract_memories(settings, user_id, message_id) after an answer: add, update or delete
                                                    facts (the Mem0 pattern), in the background
Facts are found by meaning (pgvector) when they have an embedding, by words otherwise.
Sensitive data is never kept: the extraction prompt says so, and `is_sensitive` catches
numbers that look like accounts, cards or tax ids.
"""

import json
import logging
import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import prompts, runtime
from src.chats.models import Chat, Message
from src.chats.repositories import ChatRepository
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.identity.models import User
from src.memories.enums import MemoryCategory
from src.memories.models import UserMemory
from src.memories.repositories import MemoryRepository

log = logging.getLogger(__name__)
CATEGORIES = {c.value for c in MemoryCategory}
# 8+ digits, maybe split by spaces, dots or dashes: an account, a card, an IBAN, a NIF...
LONG_NUMBER = re.compile(r"\d(?:[\s.-]?\d){7,}")


def is_sensitive(text: str) -> bool:
    return bool(LONG_NUMBER.search(text))


async def relevant_facts(
    db: AsyncSession, settings: Settings, user_id: uuid.UUID, text: str
) -> list[UserMemory]:
    """The pinned facts, then the closest to `text`, within memory_context_chars."""
    if not settings.memory_enabled:
        return []
    repo = MemoryRepository(db)
    candidates = await repo.pinned(user_id)
    embedding = await runtime.embed(settings, text) if text.strip() else None
    found = await repo.search(user_id, text, embedding, limit=12)
    if not found:
        found = await repo.recent(user_id, limit=8)
    for m in found:
        if m not in candidates:
            candidates.append(m)
    chosen: list[UserMemory] = []
    total = 0
    for m in candidates:
        total += len(m.content) + 3
        if total > settings.memory_context_chars:
            break
        chosen.append(m)
    await repo.touch([m.id for m in chosen])
    return chosen


async def save_fact(
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    content: str,
    category: str = MemoryCategory.OTHER,
    source_message_id: uuid.UUID | None = None,
    pinned: bool = False,
) -> UserMemory | None:
    """A new fact (None if it is sensitive). The caller commits."""
    content = content.strip()[:500]
    if not content or is_sensitive(content):
        return None
    memory = UserMemory(
        user_id=user_id,
        category=category if category in CATEGORIES else MemoryCategory.OTHER,
        content=content,
        embedding=await runtime.embed(settings, content),
        source_message_id=source_message_id,
        pinned=pinned,
    )
    MemoryRepository(db).add(memory)
    return memory


def _operations(raw: str) -> list[dict]:
    raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        ops = json.loads(raw)
    except ValueError:
        return []
    return [op for op in ops if isinstance(op, dict)] if isinstance(ops, list) else []


async def extract_memories(settings: Settings, user_id: uuid.UUID, message_id: uuid.UUID) -> None:
    """After an answer: what it teaches about the user goes into their memory."""
    if not settings.memory_enabled:
        return
    try:
        async with get_sessionmaker()() as db:
            answer = await db.get(Message, message_id)
            user = await db.get(User, user_id)
            if not answer or not user:
                return
            chat = await db.get(Chat, answer.chat_id)
            if not chat or chat.user_id != user_id:
                return
            messages = await ChatRepository(db).messages(chat.id)
            question = next(
                (m for m in reversed(messages) if m.seq < answer.seq and m.role == "user"), None
            )
            if not question or len(question.content.strip()) < 12:
                return  # "olá", "obrigado": nothing to learn
            repo = MemoryRepository(db)
            embedding = await runtime.embed(settings, question.content)
            known = await repo.search(user_id, question.content, embedding, limit=10)
            ids = {str(i + 1): m for i, m in enumerate(known)}
            raw = await runtime.complete(
                settings,
                prompts.memory_prompt(
                    user.full_name,
                    [(i, m.content) for i, m in ids.items()],
                    question.content,
                    answer.content,
                ),
            )
            for op in _operations(raw)[:5]:
                target = ids.get(str(op.get("id", "")))
                content = str(op.get("content", "")).strip()
                if op.get("op") == "add" and op.get("category") in CATEGORIES:
                    await save_fact(
                        db, settings, user_id, content, op["category"], source_message_id=answer.id
                    )
                elif op.get("op") == "update" and target and content and not is_sensitive(content):
                    target.content = content[:500]
                    target.embedding = await runtime.embed(settings, target.content)
                    target.source_message_id = answer.id
                elif op.get("op") == "delete" and target and not target.pinned:
                    target.deleted_at = utcnow()
            await db.commit()
    except Exception:
        log.exception("memória da mensagem %s", message_id)
