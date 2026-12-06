"""Background agents and notifications: what the agent's tools and the routes do.

send(db, settings, user_id, chat_id, args)   a new agent, queued for the worker
find / report / tell / stop / answer          by id (or its first 8 characters) or title
AgentService                                  the same for the user's panel (routes)
"""

import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import runs, workspace
from src.chats.models import Chat
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, utcnow
from src.core.exceptions import BadRequestException, NotFoundException
from src.identity.models import User
from src.identity.repositories import SettingsRepository
from src.identity.schemas import SettingsResponse
from src.jobs import crew, news
from src.jobs.enums import ACTIVE, AgentStatus, JobKind
from src.jobs.models import BackgroundAgent, Job, ScheduledJob
from src.jobs.repositories import (
    AgentRepository,
    NotificationRepository,
    ScheduleRepository,
    last_user_words,
)
from src.jobs.schemas import (
    AgentResponse,
    AgentSummary,
    AnswerAgentRequest,
    NotificationResponse,
    PatchScheduledJobRequest,
    ScheduledJobResponse,
    TellAgentRequest,
)


class JobError(Exception):
    """Said to the model as the tool's error, or to the user as a 400."""


def short(agent: BackgroundAgent) -> dict:
    return {
        "agent": str(agent.id)[:8], "title": agent.title, "kind": agent.kind,
        "status": agent.status, "progress": agent.progress,
        **({"waiting_for": agent.pending["label"]} if agent.pending else {}),
    }  # fmt: skip


def compose_brief(words: str, brief: str, inputs: str = "", returns: str = "") -> str:
    parts = [f"O pedido do utilizador, nas palavras dele: «{words}»"] if words else []
    parts.append(f"O que tens de fazer: {brief}")
    if inputs:
        parts.append(f"O que já se sabe (dados, ligações, ficheiros): {inputs}")
    if returns:
        parts.append(f"O que deves entregar: {returns}")
    return "\n\n".join(parts)


async def create(
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    chat_id: uuid.UUID | None,
    kind: str,
    title: str,
    brief: str,
    review: bool = False,
) -> BackgroundAgent:
    """A new agent and its job (not committed). Used by send_agent and scheduled jobs."""
    prefs = SettingsResponse.model_validate(await SettingsRepository(db).data(user_id))
    chat = await db.get(Chat, chat_id) if chat_id else None
    model, effort = await crew.choose(settings, prefs, kind, chat.model if chat else None)
    agent_id = uuid.uuid4()
    agent = BackgroundAgent(
        id=agent_id, user_id=user_id, chat_id=chat_id, kind=kind, title=title[:120],
        brief=brief, model=model, effort=effort, area=f"agents/{agent_id}", review=review,
        work_chat_id=await news.work_chat(db, user_id, title),
    )  # fmt: skip
    db.add(agent)
    await db.flush()
    db.add(Job(user_id=user_id, kind=JobKind.AGENT, ref_id=agent_id))
    return agent


async def send(
    db: AsyncSession, settings: Settings, user_id: uuid.UUID, chat_id: uuid.UUID | None, args: dict
) -> dict:
    kind = str(args.get("type", ""))
    title = str(args.get("title", "")).strip()
    brief = str(args.get("brief", "")).strip()
    if not crew.member(kind) or kind == "reviewer":
        kinds = ", ".join(k for k in crew.CREW if k != "reviewer")
        raise JobError(f"o tipo é um destes: {kinds}")
    if not title or not brief:
        raise JobError("diz o título e o que o agente tem de fazer (brief)")
    if await AgentRepository(db).active_count(user_id) >= settings.agents_per_user:
        raise JobError(
            f"já tens {settings.agents_per_user} agentes a trabalhar: espera que um acabe "
            "ou para um"
        )
    words = await last_user_words(db, chat_id)
    full = compose_brief(words, brief, str(args.get("inputs", "")), str(args.get("returns", "")))
    review = bool(args.get("review", kind == "builder"))  # what the builder makes is reviewed
    agent = await create(db, settings, user_id, chat_id, kind, title, full, review)
    await db.commit()
    return {
        **short(agent),
        "note": "corre em segundo plano; quando acabar, a notícia aparece nesta conversa",
    }


async def find(db: AsyncSession, user_id: uuid.UUID, ref: str) -> BackgroundAgent:
    ref = (ref or "").strip().lower()
    if not ref:
        raise JobError("diz qual agente (o código ou o título)")
    agents = await AgentRepository(db).mine(user_id, limit=50)
    by_id = [a for a in agents if str(a.id).startswith(ref)]
    if len(by_id) == 1:
        return by_id[0]
    by_title = [a for a in agents if ref in a.title.lower()]
    active = [a for a in by_title if a.status in ACTIVE]
    found = by_title if len(by_title) == 1 else active
    if len(found) == 1:
        return found[0]
    if not found and not by_title:
        raise JobError(f"não encontrei nenhum agente «{ref}» (vê list_agents)")
    names = ", ".join(f"{str(a.id)[:8]} {a.title}" for a in (found or by_title)[:5])
    raise JobError(f"há mais do que um: {names}. Diz o código")


async def mine(db: AsyncSession, user_id: uuid.UUID) -> dict:
    return {"agents": [short(a) for a in await AgentRepository(db).mine(user_id, limit=10)]}


async def report(db: AsyncSession, user_id: uuid.UUID, ref: str) -> dict:
    agent = await find(db, user_id, ref)
    out = {**short(agent), "report": agent.report, "files": agent.files[:50]}
    if agent.error:
        out["error_seen"] = agent.error
    return out


async def tell(db: AsyncSession, user_id: uuid.UUID, ref: str, message: str) -> dict:
    agent = await find(db, user_id, ref)
    message = (message or "").strip()[:4000]
    if not message:
        raise JobError("diz o que lhe dizer")
    if agent.status in ACTIVE:
        agent.notes = [*agent.notes, message]
        await db.commit()
        return {**short(agent), "note": "vai ler isto antes do próximo passo"}
    if agent.parent_id:
        raise JobError("um revisor não continua: fala com o agente que ele reviu")
    # it had finished: it carries on from its report, with what the user added
    agent.brief = (
        f"{agent.brief}\n\n---\nO teu relatório anterior:\n{agent.report}\n\n"
        f"Depois disso, o utilizador disse: «{message}». Continua a partir daí."
    )
    agent.status, agent.ended_at, agent.error, agent.progress = AgentStatus.QUEUED, None, None, ""
    db.add(Job(user_id=user_id, kind=JobKind.AGENT, ref_id=agent.id))
    await db.commit()
    return {**short(agent), "note": "voltou ao trabalho com isso"}


async def stop(db: AsyncSession, user_id: uuid.UUID, ref: str) -> dict:
    agent = await find(db, user_id, ref)
    if agent.status not in ACTIVE:
        return {**short(agent), "note": "já não estava a trabalhar"}
    if agent.status == AgentStatus.RUNNING:
        await runs.request_cancel(agent.work_chat_id)  # the runner ends it, and says so
        return {**short(agent), "note": "vai parar no próximo passo"}
    await runs.request_cancel(agent.work_chat_id)  # a waiting run is dropped at once
    agent.status, agent.ended_at, agent.pending = AgentStatus.STOPPED, utcnow(), None
    agent.progress = "parado"
    await db.commit()
    return short(agent)


async def answer(db: AsyncSession, user_id: uuid.UUID, ref: str, approve: bool) -> dict:
    agent = await find(db, user_id, ref)
    if agent.status != AgentStatus.WAITING or not agent.pending:
        raise JobError(f"o agente «{agent.title}» não está à espera de nenhum sim")
    label = agent.pending["label"]
    agent.status, agent.pending = AgentStatus.QUEUED, None
    agent.progress = ("sim: " if approve else "não: ") + label[:190]
    db.add(Job(user_id=user_id, kind=JobKind.RESUME, ref_id=agent.id, payload={"approve": approve}))
    await db.commit()
    return {**short(agent), "note": "continua" if approve else "continua sem fazer isso"}


class AgentService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.agents = AgentRepository(db)

    async def _own(self, user: User, agent_id: uuid.UUID) -> BackgroundAgent:
        agent = await self.agents.get_owned(agent_id, user.id)
        if not agent:
            raise NotFoundException("agente não encontrado")
        return agent

    async def mine(self, user: User, chat_id: uuid.UUID | None) -> list[AgentSummary]:
        agents = await self.agents.mine(user.id, chat_id)
        return [AgentSummary.model_validate(a) for a in agents]

    async def get(self, user: User, agent_id: uuid.UUID) -> AgentResponse:
        return AgentResponse.model_validate(await self._own(user, agent_id))

    async def _act(self, user: User, agent_id: uuid.UUID, fn, *args) -> AgentResponse:
        agent = await self._own(user, agent_id)
        try:
            await fn(self.db, user.id, str(agent.id), *args)
        except JobError as e:
            raise BadRequestException(str(e)) from e
        await self.db.refresh(agent)
        return AgentResponse.model_validate(agent)

    async def stop(self, user: User, agent_id: uuid.UUID) -> AgentResponse:
        return await self._act(user, agent_id, stop)

    async def answer(
        self, user: User, agent_id: uuid.UUID, body: AnswerAgentRequest
    ) -> AgentResponse:
        return await self._act(user, agent_id, answer, body.approve)

    async def tell(self, user: User, agent_id: uuid.UUID, body: TellAgentRequest) -> AgentResponse:
        return await self._act(user, agent_id, tell, body.message)

    async def file(self, user: User, agent_id: uuid.UUID, path: str) -> Path:
        agent = await self._own(user, agent_id)
        folder = workspace.area_dir(self.settings, user.id, agent.area)
        try:
            return workspace.file_path(folder, path)
        except workspace.WorkspaceError as e:
            raise NotFoundException(str(e)) from e

    async def zip(self, user: User, agent_id: uuid.UUID) -> tuple[bytes, str]:
        agent = await self._own(user, agent_id)
        folder = workspace.area_dir(self.settings, user.id, agent.area)
        return workspace.zip_folder(folder), f"agente-{str(agent.id)[:8]}.zip"

    async def notifications(self, user: User) -> list[NotificationResponse]:
        """Each with `silent`: made in the quiet hours (or with the alerts off), so the
        apps list it without a toast or a voice."""
        found = await NotificationRepository(self.db).mine(user.id)
        prefs = SettingsResponse.model_validate(await SettingsRepository(self.db).data(user.id))
        tz = ZoneInfo(prefs.brief.timezone or self.settings.timezone)
        return [
            NotificationResponse.model_validate(n).model_copy(
                update={"silent": prefs.brief.quiet(n.created_at.astimezone(tz))}
            )
            for n in found
        ]

    async def read(self, user: User, notification_id: uuid.UUID | None) -> None:
        await NotificationRepository(self.db).mark_read(user.id, notification_id)
        await self.db.commit()

    # ------------------------------------------------------------ scheduled jobs (J13)

    async def _job(self, job: ScheduledJob) -> ScheduledJobResponse:
        from src.jobs.schedule import say  # schedule imports this module

        last = await self.db.get(BackgroundAgent, job.last_agent_id) if job.last_agent_id else None
        return ScheduledJobResponse(
            id=job.id, title=job.title, prompt=job.prompt, kind=job.kind, when=say(job.repeat),
            paused=job.paused, next_run_at=None if job.paused else job.next_run_at,
            last_run_at=job.last_run_at, last_status=last.status if last else None,
            last_error=last.error if last else None,
        )  # fmt: skip

    async def _own_job(self, user: User, job_id: uuid.UUID) -> ScheduledJob:
        job = await ScheduleRepository(self.db).get_owned(job_id, user.id)
        if not job:
            raise NotFoundException("tarefa não encontrada")
        return job

    async def jobs(self, user: User) -> list[ScheduledJobResponse]:
        return [await self._job(j) for j in await ScheduleRepository(self.db).mine(user.id)]

    async def patch_job(
        self, user: User, job_id: uuid.UUID, body: PatchScheduledJobRequest
    ) -> ScheduledJobResponse:
        from src.jobs import schedule

        job = await self._own_job(user, job_id)
        if body.paused is not None:
            await schedule.update(
                self.db, self.settings, user.id, {"job": str(job.id), "paused": body.paused}
            )
        return await self._job(job)

    async def run_job(self, user: User, job_id: uuid.UUID) -> ScheduledJobResponse:
        from src.jobs import schedule

        job = await self._own_job(user, job_id)
        await schedule.update(
            self.db, self.settings, user.id, {"job": str(job.id), "run_now": True}
        )
        return await self._job(job)

    async def delete_job(self, user: User, job_id: uuid.UUID) -> None:
        await self.db.delete(await self._own_job(user, job_id))
        await self.db.commit()


def get_agent_service(db: DbSession, settings: SettingsDep) -> AgentService:
    return AgentService(db, settings)
