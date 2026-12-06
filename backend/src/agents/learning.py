"""Procedures the agent learns by itself, which the user then validates.

A run that used at least MIN_TOOLS tools, all of them fine (no error, no refusal, not
cancelled) and without save_skill, may teach a procedure: when it ends it is marked a
candidate, with a masked transcript of what was done (`note_run`).

The decision waits for the user's next message (`on_next_message`): if it sounds like a
correction ("não, está errado", "não funcionou", "that's wrong"), nothing is learned;
otherwise the candidate is ready. Candidates nobody answered are learned after
QUIET_SECONDS (`sweep`, from the app's lifespan).

Learning (`learn`): a side model reads the transcript and either returns
{"skill": null} or a new or improved procedure. It is screened and saved as a
*proposal*: the card under the answer asks the user to validate it. Nothing is saved
as a skill without their yes.
"""

import json
import logging
import re
import uuid
from datetime import timedelta

from sqlalchemy import select

from src.agents import runtime
from src.agents.enums import ToolCallStatus
from src.agents.models import AgentRun
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.core.redact import redact, redact_args
from src.identity.models import User
from src.identity.repositories import SettingsRepository
from src.identity.schemas import SettingsResponse
from src.skills.enums import ProposalKind
from src.skills.models import SkillProposal
from src.skills.repositories import SkillRepository, slug_of
from src.skills.screening import screen

log = logging.getLogger(__name__)
MIN_TOOLS = 3
QUIET_SECONDS = 180
PROPOSAL_DAYS = 7
NOT_COUNTED = {"use_skill", "save_skill", "forget_skill"}
SOUNDS_WRONG = [
    re.compile(
        r"(?i)^\s*(n[aã]o+\b|nada disso|errado|est[aá] mal|est[aá] errad|n[aã]o era|n[aã]o "
        r"(funcionou|resultou|deu)|desfaz|volta atr[aá]s|p[aá]ra\b|no+\b|nope\b|wrong\b|that'?s "
        r"(not|wrong)|it (didn'?t|did not|doesn'?t) work|undo\b|revert\b|stop\b)"
    ),
    re.compile(
        r"(?i)\b(est[aá] errad\w*|isso est[aá] mal|n[aã]o era isso|n[aã]o foi isso que (pedi|"
        r"disse)|n[aã]o funcionou|ficou mal|enganaste-te|that'?s wrong|didn'?t work|not what i "
        r"(asked|wanted|meant))\b"
    ),
]


def sounds_wrong(text: str) -> bool:
    return any(rule.search(text or "") for rule in SOUNDS_WRONG)


def candidate(state: dict) -> bool:
    """Did this run do several things, all of them fine?"""
    if state.get("status") != "done":
        return False
    tools = state.get("tools") or []
    if any(t["status"] != ToolCallStatus.DONE for t in tools):
        return False
    if any(t["name"] == "save_skill" for t in tools):
        return False
    return sum(t["name"] not in NOT_COUNTED for t in tools) >= MIN_TOOLS


def transcript(question: str, state: dict) -> str:
    """What was asked and done, masked: typed text as its length, keys and numbers out."""
    lines = [f"Utilizador: {redact(question)[:2000]}"]
    for step in state.get("steps") or []:
        if step["role"] == "model":
            if step.get("text"):
                lines.append(f"Assistente: {redact(step['text'])[:600]}")
            for call in step.get("tool_calls") or []:
                args = json.dumps(redact_args(call.get("args") or {}), ensure_ascii=False)
                lines.append(f"Ferramenta {call['name']}({args[:300]})")
        elif step["role"] == "tool":
            result = {k: v for k, v in (step.get("result") or {}).items() if k != "_nota"}
            text = redact(json.dumps(result, ensure_ascii=False, default=str))
            lines.append(f"  → {text[:300]}")
    lines.append(f"Assistente: {redact(state.get('text', ''))[:2000]}")
    return "\n".join(lines)[-12_000:]


def used_skills(state: dict) -> list[str]:
    return [
        str(call["args"].get("name", ""))
        for step in state.get("steps") or []
        if step["role"] == "model"
        for call in step.get("tool_calls") or []
        if call["name"] == "use_skill" and isinstance(call.get("args"), dict)
    ]


async def wants_to_learn(db, user_id: uuid.UUID) -> bool:
    data = await SettingsRepository(db).data(user_id)
    return SettingsResponse(**data).learn_skills


async def after_run(
    run_id: uuid.UUID, user_id: uuid.UUID, question: str, state: dict, message_id
) -> None:
    """At the end of a run: how the procedures it followed went, and whether it may
    teach one (a candidate)."""
    async with get_sessionmaker()() as db:
        outcome = "ok" if state.get("status") == "done" else "error"
        await SkillRepository(db).finish_usage(run_id, outcome)
        await db.commit()
        if not candidate(state):
            return
        if not await wants_to_learn(db, user_id):
            return
        run = await db.get(AgentRun, run_id)
        if run:
            run.learn = {
                "status": "candidate",
                "input": transcript(question, state),
                "used": used_skills(state),
                "message_id": str(message_id) if message_id else None,
            }
            await db.commit()


async def on_next_message(chat_id: uuid.UUID, text: str) -> None:
    """The user wrote again: a correction drops the candidates of this chat, else they're
    ready to learn (after this answer, in the background)."""
    async with get_sessionmaker()() as db:
        runs = (
            await db.scalars(
                select(AgentRun).where(
                    AgentRun.chat_id == chat_id, AgentRun.learn["status"].astext == "candidate"
                )
            )
        ).all()
        for run in runs:
            wrong = sounds_wrong(text)
            run.learn = {**run.learn, "status": "corrected" if wrong else "ready"}
            if wrong:
                await SkillRepository(db).finish_usage(run.id, "corrected")
        await db.commit()


def skill_prompt(user_name: str) -> str:
    return f"""Lês um pedido terminado entre {user_name} e o seu assistente, que levou vários \
passos e resultou. Decides se ensina um procedimento: um "como se faz" reutilizável que o \
assistente deve seguir da próxima vez que surgir o mesmo tipo de pedido. Nunca falas com \
{user_name}; só escreves JSON.
Responde com um único objeto JSON e mais nada: {{"skill": null}} quando não há nada a guardar, \
ou {{"skill": {{"name": "...", "description": "...", "steps": "..."}}}}.
- Guarda só um procedimento que vai voltar a ser preciso (um relatório, uma pesquisa em vários \
passos, uma rotina numa ferramenta), não uma pergunta pontual, um facto, conversa, ou algo que um \
procedimento da lista já cobre.
- Se um procedimento foi seguido e o pedido mostrou um passo errado ou em falta, devolve-o \
melhorado, com o mesmo nome exato. Se resultou como estava, devolve null.
- name: 2 a 5 palavras. description: uma linha que começa por "Quando", a dizer a que pedidos \
serve, com menos de 160 caracteres.
- steps: passos curtos numerados que resultaram, com os nomes exatos das ferramentas entre \
acentos graves (`assim`) e o que verificar no fim. Gerais, não presos a esta vez: sem datas, \
nomes de ficheiros que não se repetem, dados de clientes ou dados pessoais de {user_name}.
- Nunca palavras-passe, chaves, códigos ou números de conta. Nunca passos que leiam segredos, \
escondam algo de {user_name} ou saltem o seu sim antes de algo arriscado.
- Menos de 1500 caracteres ao todo. Na dúvida, null."""


def skill_input(index: list[tuple[str, str]], used: list[tuple[str, str]], turns: str) -> str:
    known = "\n".join(f"- {slug}: {d}" for slug, d in index) or "(nenhum ainda)"
    followed = "".join(f"\n{slug}:\n{body}\n" for slug, body in used)
    followed = f"Procedimentos seguidos neste pedido:{followed}\n" if used else ""
    return (
        f"Procedimentos já guardados (nome: quando se usa):\n{known}\n\n{followed}"
        f"O pedido, do mais antigo para o mais recente:\n{turns}\n\nEscreve o JSON agora."
    )


def parse_skill(text: str) -> dict | None:
    """The side model's JSON -> {name, description, steps}, or None."""
    raw = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text or "")
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        skill = json.loads(raw[start : end + 1]).get("skill")
    except (ValueError, AttributeError):
        return None
    if not isinstance(skill, dict):
        return None
    name = " ".join(redact(str(skill.get("name", ""))).split())
    description = " ".join(redact(str(skill.get("description", ""))).split())
    steps = redact(str(skill.get("steps", ""))).strip()
    if not (3 <= len(name) <= 60 and 8 <= len(description) <= 200 and 20 <= len(steps) <= 3000):
        return None
    if any("[número]" in t or "[...]" in t for t in (name, description, steps)):
        return None
    return {"name": name, "description": description, "steps": steps}


async def learn(settings: Settings, run_id: uuid.UUID) -> SkillProposal | None:
    """Turn a ready candidate into a proposal for the user to validate (or nothing)."""
    async with get_sessionmaker()() as db:
        run = await db.scalar(
            select(AgentRun).where(AgentRun.id == run_id).with_for_update(skip_locked=True)
        )
        if not run or not run.learn or run.learn.get("status") not in ("candidate", "ready"):
            return None
        info = run.learn
        run.learn = {**info, "status": "learning"}
        await db.commit()
        user_id, chat_id = run.user_id, run.chat_id
        user = await db.get(User, user_id)
        repo = SkillRepository(db)
        index = await repo.index(settings, user_id)
        used = []
        for name in info.get("used") or []:
            if found := await repo.find_usable(settings, user_id, name):
                used.append((found[0].slug, found[1].body))
        status = "nothing"
        proposal = None
        try:
            prompt = skill_prompt(user.full_name if user else "o utilizador")
            reply = await runtime.complete(
                settings, f"{prompt}\n\n{skill_input(index, used, info['input'])}"
            )
            skill = parse_skill(reply)
            if skill and not screen(skill["name"], skill["description"], skill["steps"]):
                target = await repo.personal(user_id, slug_of(skill["name"]))
                proposal = SkillProposal(
                    user_id=user_id,
                    chat_id=chat_id,
                    run_id=run_id,
                    message_id=uuid.UUID(info["message_id"]) if info.get("message_id") else None,
                    kind=ProposalKind.UPDATE if target else ProposalKind.NEW,
                    target_skill_id=target.id if target else None,
                    name=skill["name"],
                    description=skill["description"],
                    body=skill["steps"],
                    expires_at=utcnow() + timedelta(days=PROPOSAL_DAYS),
                )
                db.add(proposal)
                status = "proposed"
        except Exception:
            log.exception("aprender procedimento")
            status = "failed"
        run = await db.get(AgentRun, run_id)
        if run:
            run.learn = {"status": status}  # the transcript goes: it was only for this
        await db.commit()
        return proposal


async def learn_ready(settings: Settings, chat_id: uuid.UUID) -> None:
    async with get_sessionmaker()() as db:
        ids = (
            await db.scalars(
                select(AgentRun.id).where(
                    AgentRun.chat_id == chat_id, AgentRun.learn["status"].astext == "ready"
                )
            )
        ).all()
    for run_id in ids:
        await learn(settings, run_id)


async def sweep(settings: Settings) -> None:
    """Candidates nobody answered for QUIET_SECONDS are learned now."""
    quiet = utcnow() - timedelta(seconds=QUIET_SECONDS)
    async with get_sessionmaker()() as db:
        ids = (
            await db.scalars(
                select(AgentRun.id).where(
                    AgentRun.learn["status"].astext.in_(["candidate", "ready"]),
                    AgentRun.ended_at < quiet,
                )
            )
        ).all()
    for run_id in ids:
        await learn(settings, run_id)
