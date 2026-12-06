import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.enums import RunStatus, ToolCallStatus
from src.agents.models import AgentRun, Persona, ToolCall, ToolLimit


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

    async def unfinished(self, chat_id: uuid.UUID) -> list[AgentRun]:
        query = select(AgentRun).where(
            AgentRun.chat_id == chat_id,
            AgentRun.status.in_([RunStatus.RUNNING, RunStatus.WAITING]),
        )
        return list((await self.db.scalars(query)).all())

    def add(self, run: AgentRun) -> None:
        self.db.add(run)

    async def cancel_pending_calls(self, run_id: uuid.UUID) -> None:
        await self.db.execute(
            update(ToolCall)
            .where(ToolCall.run_id == run_id, ToolCall.status == ToolCallStatus.PENDING)
            .values(status=ToolCallStatus.CANCELLED)
        )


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
