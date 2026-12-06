import datetime as dt
import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.enums import RunStatus, ToolCallStatus
from src.agents.models import AgentRun, ModelUsage, Persona, ToolCall, ToolLimit
from src.identity.models import User


class PersonaRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def active(self) -> Persona | None:
        return await self.db.scalar(select(Persona).where(Persona.active))

    async def get(self, persona_id: uuid.UUID) -> Persona | None:
        return await self.db.get(Persona, persona_id)

    async def list_all(self) -> list[Persona]:
        return list((await self.db.scalars(select(Persona).order_by(Persona.version.desc()))).all())

    async def next_version(self) -> int:
        return (await self.db.scalar(select(func.max(Persona.version))) or 0) + 1

    async def deactivate_all(self) -> None:
        await self.db.execute(update(Persona).where(Persona.active).values(active=False))

    def add(self, persona: Persona) -> None:
        self.db.add(persona)


class RunRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, run_id: uuid.UUID) -> AgentRun | None:
        return await self.db.get(AgentRun, run_id)

    async def rate_answer(self, message_id: uuid.UUID, rating: int | None) -> None:
        """The user's thumbs, on the run that wrote this answer."""
        query = update(AgentRun).where(AgentRun.message_id == message_id)
        await self.db.execute(query.values(rating=rating))

    async def link_answer(self, run_id: uuid.UUID, message_id: uuid.UUID) -> None:
        query = update(AgentRun).where(AgentRun.id == run_id).values(message_id=message_id)
        await self.db.execute(query)

    async def unfinished(self, chat_id: uuid.UUID) -> list[AgentRun]:
        query = select(AgentRun).where(
            AgentRun.chat_id == chat_id,
            AgentRun.status.in_([RunStatus.RUNNING, RunStatus.WAITING]),
        )
        return list((await self.db.scalars(query)).all())

    def add(self, run: AgentRun) -> None:
        self.db.add(run)

    async def cancel_pending_calls(self, run_id: uuid.UUID) -> list[ToolCall]:
        """The run's calls still waiting for a yes, now cancelled (for the audit)."""
        query = select(ToolCall).where(
            ToolCall.run_id == run_id, ToolCall.status == ToolCallStatus.PENDING
        )
        calls = list((await self.db.scalars(query)).all())
        for call in calls:
            call.status = ToolCallStatus.CANCELLED
        return calls


class ToolCallRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, call_id: uuid.UUID) -> ToolCall | None:
        return await self.db.get(ToolCall, call_id)

    def add(self, call: ToolCall) -> None:
        self.db.add(call)


class ToolLimitRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def of(self, user_id: uuid.UUID) -> list[ToolLimit]:
        query = select(ToolLimit).where(ToolLimit.user_id == user_id)
        return list((await self.db.scalars(query)).all())

    async def replace(self, user_id: uuid.UUID, rows: list[ToolLimit]) -> None:
        await self.db.execute(delete(ToolLimit).where(ToolLimit.user_id == user_id))
        self.db.add_all(rows)


class UsageRepository:
    """tbl_model_usage summed up (the admin's Uso tab). `by_user` joins the users, for
    grouping by their department."""

    def __init__(self, db: AsyncSession):
        self.db = db

    def _since(self, columns: list, since: dt.datetime, by_user: bool):
        query = select(*columns).where(ModelUsage.at >= since)
        return query.join(User, User.id == ModelUsage.user_id) if by_user else query

    async def grouped(self, key, since: dt.datetime, by_user: bool = False) -> list:
        """(key, calls, tokens in, tokens out, cost, errors, avg first ms, avg ms), the
        most expensive first."""
        spent = func.coalesce(func.sum(ModelUsage.cost), 0.0)
        columns = [
            key, func.count(), func.coalesce(func.sum(ModelUsage.tokens_in), 0),
            func.coalesce(func.sum(ModelUsage.tokens_out), 0), spent,
            func.count().filter(ModelUsage.ok.is_(False)), func.avg(ModelUsage.first_ms),
            func.avg(ModelUsage.ms),
        ]  # fmt: skip
        query = self._since(columns, since, by_user).group_by(key)
        return list(
            (await self.db.execute(query.order_by(spent.desc(), func.count().desc()))).all()
        )

    async def costs(self, key, since: dt.datetime, by_user: bool = False) -> dict:
        query = self._since([key, func.coalesce(func.sum(ModelUsage.cost), 0.0)], since, by_user)
        return {k: float(v) for k, v in (await self.db.execute(query.group_by(key))).all()}
