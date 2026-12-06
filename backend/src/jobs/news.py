"""What background agents tell the user: a notification at once, and a message in the
conversation they came from, posted when nothing is being answered there (`deliver`,
on every tick of the worker), so it never cuts into an answer.

    tell(db, agent, text)     news (waiting for a yes, stopped...)
    finished(db, agent)       the report; or first the reviewer, when it was asked for
    failed(db, agent, text)   a reviewer that fails still delivers the work it reviewed
"""

import logging
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.enums import RunStatus
from src.agents.repositories import RunRepository
from src.chats.enums import MessageRole
from src.chats.models import Chat, Message
from src.chats.repositories import ChatRepository
from src.core.database import get_sessionmaker, utcnow
from src.jobs.enums import AgentStatus, JobKind
from src.jobs.models import BackgroundAgent, Job, Notification
from src.jobs.repositories import AgentRepository

log = logging.getLogger(__name__)
MAX_FILES_SHOWN = 8


def tell(db: AsyncSession, agent: BackgroundAgent, text: str) -> None:
    agent.news = text
    first, _, rest = text.partition("\n")
    db.add(
        Notification(
            user_id=agent.user_id, title=first[:200], body=rest.strip()[:1000],
            chat_id=agent.chat_id, kind="agent", ref=str(agent.id),
        )
    )  # fmt: skip


def _files(agent: BackgroundAgent) -> str:
    if not agent.files:
        return ""
    names = [f["path"] for f in agent.files[:MAX_FILES_SHOWN]]
    more = len(agent.files) - len(names)
    tail = f" e mais {more}" if more > 0 else ""
    return f"\n\nFicheiros: {', '.join(names)}{tail} (no painel dos agentes)."


def reviewer_brief(agent: BackgroundAgent) -> str:
    return (
        f"Revê o trabalho de outro agente, antes de o utilizador o receber.\n\n"
        f"O pedido que ele recebeu:\n{agent.brief}\n\nO relatório dele:\n{agent.report}\n\n"
        "Os ficheiros estão na tua pasta. Verifica se o trabalho faz o que foi pedido e se "
        "funciona (abre, corre, lê). Corrige só o que for pequeno; o resto, aponta. "
        "Relatório: está bom ou não, e porquê, em poucas linhas."
    )


async def finished(db: AsyncSession, agent: BackgroundAgent) -> None:
    if agent.review and agent.parent_id is None:
        agent.status, agent.ended_at = AgentStatus.RUNNING, None
        agent.progress = "o revisor está a ver o trabalho"
        reviewer = BackgroundAgent(
            id=uuid.uuid4(), user_id=agent.user_id, chat_id=agent.chat_id,
            work_chat_id=await work_chat(db, agent.user_id, f"Revisão: {agent.title}"),
            kind="reviewer", title=f"Revisão: {agent.title}"[:120],
            brief=reviewer_brief(agent), model=agent.model, effort="low", area=agent.area,
            parent_id=agent.id,
        )  # fmt: skip
        db.add(reviewer)
        await db.flush()
        db.add(Job(user_id=agent.user_id, kind=JobKind.AGENT, ref_id=reviewer.id))
        return
    if agent.parent_id:
        parent = await db.get(BackgroundAgent, agent.parent_id)
        if parent:
            parent.status, parent.ended_at, parent.progress = AgentStatus.DONE, utcnow(), "revisto"
            parent.files = agent.files
            tell(
                db, parent,
                f"O agente «{parent.title}» terminou e o revisor viu o trabalho.\n\n"
                f"{parent.report}\n\n**Revisão:** {agent.report}{_files(parent)}",
            )  # fmt: skip
        return
    tell(db, agent, f"O agente «{agent.title}» terminou.\n\n{agent.report}{_files(agent)}")


async def failed(db: AsyncSession, agent: BackgroundAgent, text: str) -> None:
    parent = await db.get(BackgroundAgent, agent.parent_id) if agent.parent_id else None
    if parent is None:
        tell(db, agent, text)
        return
    parent.status, parent.ended_at, parent.progress = AgentStatus.DONE, utcnow(), "sem revisão"
    tell(
        db, parent,
        f"O agente «{parent.title}» terminou, mas a revisão não se fez ({text})\n\n"
        f"{parent.report}{_files(parent)}",
    )  # fmt: skip


async def work_chat(db: AsyncSession, user_id: uuid.UUID, title: str) -> uuid.UUID:
    """An agent's own conversation: its runs and its tool audit (never listed)."""
    chat = Chat(id=uuid.uuid4(), user_id=user_id, title=f"Agente: {title}"[:200], kind="agent")
    db.add(chat)
    await db.flush()
    return chat.id


async def deliver() -> int:
    """Post waiting news in their conversations, where nothing is being answered now."""
    posted = 0
    async with get_sessionmaker()() as db:
        agents = await AgentRepository(db).with_news()
    for agent_id in [a.id for a in agents]:
        async with get_sessionmaker()() as db:
            agent = await db.get(BackgroundAgent, agent_id)
            if not agent or not agent.news:  # pragma: no cover - taken by another worker
                continue
            if agent.chat_id is None:  # the conversation was deleted: the notification stays
                agent.news = ""
                await db.commit()
                continue
            busy = any(
                r.status == RunStatus.RUNNING
                for r in await RunRepository(db).unfinished(agent.chat_id)
            )
            if busy:
                continue
            chat = await db.get(Chat, agent.chat_id)
            seq = await ChatRepository(db).count_messages(agent.chat_id)
            db.add(
                Message(
                    chat_id=agent.chat_id, seq=seq, role=MessageRole.ASSISTANT,
                    content=agent.news, tool_calls=[],
                )
            )  # fmt: skip
            agent.news = ""
            if chat:
                chat.updated_at = utcnow()
            try:
                await db.commit()
                posted += 1
            except IntegrityError:  # a question took that place: next tick
                await db.rollback()
    return posted
