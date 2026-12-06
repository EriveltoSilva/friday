"""Procedures found across runs, once a night (OpenJarvis' learning/agents/skill_discovery.py,
made to fit here): the same tools used in the same order in several good runs of one user
become a proposal the user validates, like the ones learned from a single run.

    sequences(runs) -> [(tools, run ids)]   the repeated sequences, longest first
    discover(settings, now) -> proposals    every user, at most PER_USER each
    loop step: due(settings, now, last)     about DISCOVERY_HOUR, once a day

Differences with OpenJarvis: a sequence counts once per run (one long run doesn't make a
habit), repeated calls of one tool count as one step, a run is good only if it ended fine
and the user didn't give it a 👎, and a shorter sequence inside a longer one seen as often
is not proposed apart. The side model names it and writes its steps from the questions and
the calls (masked); `signature` keeps a sequence from being proposed twice.
"""

import datetime as dt
import hashlib
import json
import logging
import uuid
from collections import defaultdict
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select, text

from src.agents import runtime
from src.agents.enums import ToolCallStatus
from src.agents.learning import (
    NOT_COUNTED,
    PROPOSAL_DAYS,
    parse_skill,
    skill_input,
    skill_prompt,
    wants_to_learn,
)
from src.agents.models import AgentRun, ToolCall
from src.chats.models import Message
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.core.redact import redact, redact_args
from src.identity.models import User
from src.jobs.models import Notification
from src.skills.enums import ProposalKind, ProposalStatus
from src.skills.models import SkillProposal
from src.skills.repositories import SkillRepository, slug_of
from src.skills.screening import screen

log = logging.getLogger(__name__)

DAYS = 30
MIN_RUNS = 3  # distinct good runs with the sequence
MIN_LEN, MAX_LEN = 2, 4
PER_USER = 2  # proposals a night
EXAMPLES = 3
MAX_RUNS = 500  # a user's latest good runs looked at


def signature(tools: tuple[str, ...]) -> str:
    return hashlib.sha256(">".join(tools).encode()).hexdigest()[:32]


def _steps(names: list[str]) -> list[str]:
    out: list[str] = []
    for name in names:
        if name not in NOT_COUNTED and (not out or out[-1] != name):
            out.append(name)
    return out


def sequences(runs: dict[uuid.UUID, list[str]]) -> list[tuple[tuple[str, ...], list[uuid.UUID]]]:
    """{run: its tools in order} -> the sequences in MIN_RUNS runs or more, longest first."""
    seen: dict[tuple[str, ...], list[uuid.UUID]] = defaultdict(list)
    for run_id, names in runs.items():
        steps = _steps(names)
        mine = {
            tuple(steps[i : i + n])
            for n in range(MIN_LEN, MAX_LEN + 1)
            for i in range(len(steps) - n + 1)
        }
        for seq in mine:
            if len(set(seq)) > 1:  # one tool again and again is not a procedure
                seen[seq].append(run_id)
    found = sorted(
        ((s, ids) for s, ids in seen.items() if len(ids) >= MIN_RUNS),
        key=lambda x: (-len(x[0]), -len(x[1])),
    )
    kept: list[tuple[tuple[str, ...], list[uuid.UUID]]] = []
    for seq, ids in found:
        inside = any(len(ids) <= len(k_ids) and " ".join(seq) in " ".join(k) for k, k_ids in kept)
        if not inside:
            kept.append((seq, ids))
    return kept


async def _good_runs(db, user_id: uuid.UUID, since: dt.datetime) -> dict[uuid.UUID, list[str]]:
    good = (
        select(AgentRun.id)
        .where(
            AgentRun.user_id == user_id,
            AgentRun.started_at >= since,
            AgentRun.outcome == "ok",
            or_(AgentRun.rating.is_(None), AgentRun.rating > 0),
        )
        .order_by(AgentRun.started_at.desc())
        .limit(MAX_RUNS)
    )
    bad = (
        select(ToolCall.run_id)
        .where(ToolCall.run_id.in_(good), ToolCall.status != ToolCallStatus.DONE)
        .distinct()
    )
    query = (
        select(ToolCall.run_id, ToolCall.tool_name)
        .where(ToolCall.run_id.in_(good), ToolCall.run_id.not_in(bad))
        .order_by(ToolCall.run_id, ToolCall.created_at)
    )
    runs: dict[uuid.UUID, list[str]] = defaultdict(list)
    for run_id, name in await db.execute(query):
        runs[run_id].append(name)
    return runs


async def _example(db, run_id: uuid.UUID) -> str:
    """One run as the side model reads it: the question and the calls, masked."""
    run = await db.get(AgentRun, run_id)
    lines = []
    if run and run.message_id:
        answer = await db.get(Message, run.message_id)
        question = answer and await db.scalar(
            select(Message.content).where(
                Message.chat_id == answer.chat_id, Message.seq == answer.seq - 1
            )
        )
        if question:
            lines.append(f"Utilizador: {redact(question)[:600]}")
    calls = await db.scalars(
        select(ToolCall).where(ToolCall.run_id == run_id).order_by(ToolCall.created_at)
    )
    for call in calls:
        args = json.dumps(redact_args(call.arguments or {}), ensure_ascii=False, default=str)
        lines.append(f"Ferramenta {call.tool_name}({args[:300]})")
    return "\n".join(lines)


async def _propose(settings, db, user: User, seq, run_ids, index) -> SkillProposal | None:
    examples = [
        f"Pedido {i + 1}:\n{await _example(db, r)}" for i, r in enumerate(run_ids[:EXAMPLES])
    ]
    turns = (
        f"A mesma sequência de ferramentas ({' → '.join(seq)}) resultou em {len(run_ids)} "
        f"pedidos diferentes nos últimos {DAYS} dias. Estes são alguns:\n\n" + "\n\n".join(examples)
    )
    reply = await runtime.complete(
        settings, f"{skill_prompt(user.full_name)}\n\n{skill_input(index, [], turns)}"
    )
    skill = parse_skill(reply)
    if not skill or screen(skill["name"], skill["description"], skill["steps"]):
        return None
    target = await SkillRepository(db).personal(user.id, slug_of(skill["name"]))
    return SkillProposal(
        user_id=user.id,
        kind=ProposalKind.UPDATE if target else ProposalKind.NEW,
        target_skill_id=target.id if target else None,
        name=skill["name"],
        description=skill["description"],
        body=skill["steps"],
        signature=signature(seq),
        expires_at=utcnow() + dt.timedelta(days=PROPOSAL_DAYS),
    )


async def discover_for(settings: Settings, user_id: uuid.UUID) -> list[SkillProposal]:
    async with get_sessionmaker()() as db:
        user = await db.get(User, user_id)
        if not user or not await wants_to_learn(db, user_id):
            return []
        runs = await _good_runs(db, user_id, utcnow() - dt.timedelta(days=DAYS))
        known = set(
            (
                await db.scalars(
                    select(SkillProposal.signature).where(
                        SkillProposal.user_id == user_id, SkillProposal.signature.is_not(None)
                    )
                )
            ).all()
        )
        index = await SkillRepository(db).index(settings, user_id)
        made: list[SkillProposal] = []
        for seq, run_ids in sequences(runs):
            if len(made) >= PER_USER:
                break
            if signature(seq) in known:
                continue
            try:
                proposal = await _propose(settings, db, user, seq, run_ids, index)
            except Exception:
                log.exception("descobrir procedimentos")
                break
            if proposal is None:  # the model saw nothing worth keeping: not asked again
                proposal = SkillProposal(
                    user_id=user_id, kind=ProposalKind.NEW, name="-", description="-",
                    body="-", signature=signature(seq), status=ProposalStatus.EXPIRED,
                    expires_at=utcnow(),
                )  # fmt: skip
                db.add(proposal)
                continue
            db.add(proposal)
            made.append(proposal)
        if made:  # the procedures page has them, under "Pendentes"
            names = ", ".join(f"«{p.name}»" for p in made)
            db.add(
                Notification(
                    user_id=user_id,
                    kind="skill",
                    ref="discovery",
                    title="Encontrei procedimentos que repetes: validar o aprendizado?",
                    body=f"{names}. Vê-os em Os meus procedimentos → Pendentes.",
                )
            )
        await db.commit()
        return made


async def discover(settings: Settings) -> int:
    """Every user with good runs lately; one process at a time (an advisory lock)."""
    since = utcnow() - dt.timedelta(days=DAYS)
    async with get_sessionmaker()() as db:
        if not await db.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtext('baio:discovery'))")
        ):
            return 0
        users = (
            await db.scalars(
                select(AgentRun.user_id)
                .where(AgentRun.started_at >= since, AgentRun.outcome == "ok")
                .group_by(AgentRun.user_id)
                .having(func.count() >= MIN_RUNS)
            )
        ).all()
        total = 0
        for user_id in users:
            total += len(await discover_for(settings, user_id))
        await db.commit()
    return total


def due(settings: Settings, now: dt.datetime, last: dt.date | None) -> bool:
    """About settings.discovery_hour (the server's clock: settings.timezone), once a day."""
    if settings.discovery_hour < 0:
        return False
    local = now.astimezone(ZoneInfo(settings.timezone))
    return local.hour == settings.discovery_hour and local.date() != last
