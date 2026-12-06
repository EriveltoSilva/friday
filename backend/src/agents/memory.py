"""What the agent remembers about each user (Docs/PRD.md, "Memória").

    relevant_facts(db, settings, user_id, text)     the facts for the next answer
    save_fact(db, settings, user_id, content, ...)  remember one (the `remember` tool, the page)
    extract_memories(settings, user_id, message_id) after an answer: add, update or delete
                                                    facts (the Mem0 pattern), in the background
    learn_from_turns(settings, user_id, chat_id, messages)   the same, over many turns at
                                                    once (a voice call that ended, the welcome chat)
    idle_sweep(settings)                            a conversation gone quiet, with
                                                    memory_idle_turns new questions: one
                                                    more pass over them all
Facts are found by meaning (pgvector) and by words, fused with weighted RRF.
Each fact has a trust (OpenJarvis' tiers): the user's own words are trusted, learned facts
"auto"; a fact learned after a tool read what others wrote (an email, a page, a connector:
Tool.external), or that reads like an instruction (the skills' screening rules), is
"untrusted": kept for the user to review and promote, never sent to a model.
Sensitive data is never kept: the extraction prompt says so, and `is_sensitive` catches
numbers that look like accounts, cards or tax ids, and secret words (password, PIN...).
One extraction at a time per user (an advisory lock), so two never change the same facts.
"""

import json
import logging
import re
import uuid
from datetime import timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import prompts, runtime
from src.chats.models import Chat, Message
from src.chats.repositories import ChatRepository
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.core.redact import redact
from src.identity.models import User
from src.memories.enums import RECALLABLE, MemoryCategory, MemoryTrust
from src.memories.models import UserMemory
from src.memories.repositories import MemoryRepository

log = logging.getLogger(__name__)
CATEGORIES = {c.value for c in MemoryCategory}
# 8+ digits, maybe split by spaces, dots or dashes: an account, a card, an IBAN, a NIF...
LONG_NUMBER = re.compile(r"\d(?:[\s.-]?\d){7,}")
SECRET_WORDS = re.compile(
    r"(?i)\b(palavras?[- ]passe|passwords?|passphrase|pin|c[oó]digos? (de acesso|secretos?|otp|"
    r"sms|de seguran[cç]a)|chaves? (privadas?|de api|de acesso)|api keys?|tokens? de acesso|"
    r"one-time code|2fa)\b"
)
MAX_FACT = 240
MAX_OPERATIONS = 5
MIN_SAID = 20  # characters the user said in a call before it is worth a memory pass


def is_sensitive(text: str) -> bool:
    return bool(LONG_NUMBER.search(text) or SECRET_WORDS.search(text))


def flagged(text: str) -> bool:
    """It reads like an instruction to the agent (hide, skip the yes, ignore the rules)."""
    from src.skills.screening import RULES  # here: screening imports the tools, which import us

    return any(rule.search(text) for rule, _ in RULES)


def tainted(tool_calls: list[dict]) -> bool:
    """A tool that reads what others wrote ran here (Tool.external)."""
    from src.agents.tools import external_tools

    names = external_tools()
    return any(c.get("name") in names and c.get("status") == "done" for c in tool_calls or [])


def lowest(a: str, b: str) -> str:
    """The lower of two trusts: untrusted < auto < trusted (an unknown one: untrusted)."""
    order = [MemoryTrust.UNTRUSTED, MemoryTrust.AUTO, MemoryTrust.TRUSTED]
    return min((t if t in RECALLABLE else MemoryTrust.UNTRUSTED for t in (a, b)), key=order.index)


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
    trust: str = MemoryTrust.AUTO,
) -> UserMemory | None:
    """A new fact (None if it is sensitive): untrusted when it reads like an instruction.
    The caller commits."""
    content = " ".join(content.split())[:500]
    if not content or is_sensitive(content):
        return None
    if flagged(content):
        trust = MemoryTrust.UNTRUSTED
    memory = UserMemory(
        trust=trust,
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


async def _one_at_a_time(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Holds until the end of the transaction: another extraction for this user waits."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"memory:{user_id}"})


async def _apply(
    db: AsyncSession,
    settings: Settings,
    user: User,
    conversation: str,
    query: str,
    source_message_id: uuid.UUID | None,
    trust: str = MemoryTrust.AUTO,
) -> None:
    """Ask the model what the conversation teaches, and apply it (the caller commits)."""
    repo = MemoryRepository(db)
    embedding = await runtime.embed(settings, query)
    known = await repo.search(user.id, query, embedding, limit=10)
    ids = {str(i + 1): m for i, m in enumerate(known)}  # only these may be changed
    raw = await runtime.complete(
        settings,
        prompts.memory_prompt(
            user.full_name, [(i, m.content) for i, m in ids.items()], redact(conversation)
        ),
    )
    for op in _operations(raw)[:MAX_OPERATIONS]:
        target = ids.get(str(op.get("id", "")))
        content = " ".join(str(op.get("content", "")).split())
        if len(content) > MAX_FACT or redact(content) != content:
            continue  # too long, or it carried something redact had to take out
        if op.get("op") == "add" and op.get("category") in CATEGORIES:
            await save_fact(
                db, settings, user.id, content, op["category"], source_message_id, trust=trust
            )
        elif op.get("op") == "update" and target and content and not is_sensitive(content):
            said = MemoryTrust.UNTRUSTED if flagged(content) else trust
            target.trust = lowest(target.trust, said)
            target.content = content[:500]
            target.embedding = await runtime.embed(settings, target.content)
            target.source_message_id = source_message_id
        elif op.get("op") == "delete" and target and not target.pinned and trust in RECALLABLE:
            # (what others wrote never makes the BAIO forget)
            target.deleted_at = utcnow()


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
            await _one_at_a_time(db, user_id)
            conversation = (
                f"{user.full_name}: {question.content[:3000]}\nAssistente: {answer.content[:3000]}"
            )
            trust = MemoryTrust.UNTRUSTED if tainted(answer.tool_calls) else MemoryTrust.AUTO
            await _apply(db, settings, user, conversation, question.content, answer.id, trust)
            await db.commit()
    except Exception:
        log.exception("memória da mensagem %s", message_id)


async def learn_from_turns(
    settings: Settings, user_id: uuid.UUID, chat_id: uuid.UUID, messages: list[Message]
) -> bool:
    """One memory pass over many turns (a voice call that ended, the welcome chat): only
    when the user said at least MIN_SAID characters. True when it ran."""
    said = " ".join(m.content for m in messages if m.role == "user").strip()
    if not settings.memory_enabled or len(said) < MIN_SAID:
        return False
    try:
        async with get_sessionmaker()() as db:
            user = await db.get(User, user_id)
            if not user:
                return False
            await _one_at_a_time(db, user_id)
            conversation = "\n".join(
                f"{user.full_name if m.role == 'user' else 'Assistente'}: {m.content[:1500]}"
                for m in messages
            )
            last = messages[-1].id if messages else None
            calls = [c for m in messages for c in m.tool_calls or []]
            trust = MemoryTrust.UNTRUSTED if tainted(calls) else MemoryTrust.AUTO
            await _apply(db, settings, user, conversation, said[:2000], last, trust)
            await db.commit()
        return True
    except Exception:
        log.exception("memória da conversa %s", chat_id)
        return False


async def idle_sweep(settings: Settings) -> int:
    """Conversations quiet for memory_idle_min with memory_idle_turns new questions since
    the last pass: one pass over those turns, which catches what the pass after each
    answer missed (a preference said in pieces, a correction). Each conversation is
    claimed first (memory_seq moves), so two processes never pass the same turns.
    How many were passed."""
    if not settings.memory_enabled:
        return 0
    now = utcnow()
    quiet, oldest = now - timedelta(minutes=settings.memory_idle_min), now - timedelta(days=2)
    async with get_sessionmaker()() as db:
        asked = func.count().filter(Message.role == "user")
        rows = (
            await db.execute(
                select(Chat.id, Chat.user_id, Chat.memory_seq, func.max(Message.seq))
                .join(Message, Message.chat_id == Chat.id)
                .where(Chat.kind == "chat", Chat.updated_at < quiet, Chat.updated_at > oldest,
                       Message.seq >= Chat.memory_seq)
                .group_by(Chat.id)
                .having(asked >= settings.memory_idle_turns)
                .limit(20)
            )
        ).all()  # fmt: skip
    passed = 0
    for chat_id, user_id, seen, last in rows:
        async with get_sessionmaker()() as db:
            claimed = await db.execute(
                update(Chat).where(Chat.id == chat_id, Chat.memory_seq == seen)
                .values(memory_seq=last + 1).returning(Chat.id)
            )  # fmt: skip
            if claimed.first() is None:
                continue  # another process took it
            await db.commit()
            messages = [m for m in await ChatRepository(db).messages(chat_id) if m.seq >= seen]
        passed += await learn_from_turns(settings, user_id, chat_id, messages[-40:])
    return passed
