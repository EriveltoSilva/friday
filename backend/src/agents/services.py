"""The persona and the organisation's rules (administrators only).

Every edit is a new version, active at once; any earlier version can be made active
again. With nothing saved, the agent uses the built-in persona (prompts.PERSONA).
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import rates
from src.agents.models import Persona, ToolLimit
from src.agents.prompts import PERSONA
from src.agents.repositories import PersonaRepository, ToolLimitRepository
from src.agents.schemas import (
    PersonaResponse,
    ToolLimitsResponse,
    ToolLimitSummary,
    UpdatePersonaRequest,
    UpdateToolLimitsRequest,
)
from src.agents.tools import TOOLS
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession
from src.core.exceptions import BadRequestException, NotFoundException
from src.identity.models import User
from src.identity.repositories import UserRepository

BUILT_IN = PersonaResponse(
    id=None, version=0, content=PERSONA, rules="", active=True, created_at=None
)


class PersonaService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.personas = PersonaRepository(db)

    async def list_versions(self) -> list[PersonaResponse]:
        saved = [PersonaResponse.model_validate(p) for p in await self.personas.list_all()]
        builtin = BUILT_IN.model_copy(update={"active": not any(p.active for p in saved)})
        return [*saved, builtin]

    async def update(self, admin: User, body: UpdatePersonaRequest) -> PersonaResponse:
        await self.personas.deactivate_all()
        persona = Persona(
            version=await self.personas.next_version(),
            content=body.content.strip(),
            rules=body.rules.strip(),
            active=True,
            created_by=admin.id,
        )
        self.personas.add(persona)
        await self.db.commit()
        return PersonaResponse.model_validate(persona)

    async def activate(self, persona_id: uuid.UUID) -> PersonaResponse:
        persona = await self.personas.get(persona_id)
        if not persona:
            raise NotFoundException("versão não encontrada")
        await self.personas.deactivate_all()
        persona.active = True
        await self.db.commit()
        await self.db.refresh(persona)
        return PersonaResponse.model_validate(persona)

    async def use_built_in(self) -> PersonaResponse:
        await self.personas.deactivate_all()
        await self.db.commit()
        return BUILT_IN


def get_persona_service(db: DbSession) -> PersonaService:
    return PersonaService(db)


class ToolLimitService:
    """How often one user may run each tool (administrators only; agents/rates.py): the
    defaults from the settings, and what the administrator changed for that user."""

    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.limits = ToolLimitRepository(db)

    async def _user(self, user_id: uuid.UUID) -> None:
        if not await UserRepository(self.db).get(user_id):
            raise NotFoundException("utilizador não encontrado")

    async def get(self, user_id: uuid.UUID) -> ToolLimitsResponse:
        await self._user(user_id)
        base = rates.defaults(self.settings)
        rows = await self.limits.of(user_id)
        mine = {r.tool_name: rates.Rate(r.per_minute, r.per_hour) for r in rows}

        def summary(name: str) -> ToolLimitSummary:
            limit = rates.resolve(base, mine, name)
            return ToolLimitSummary(
                name=name, source=limit.source, shared=limit.shared, **limit.rate._asdict()
            )

        return ToolLimitsResponse(
            every=summary(rates.EVERY), tools=[summary(n) for n in sorted(TOOLS)]
        )

    async def update(self, user_id: uuid.UUID, body: UpdateToolLimitsRequest) -> ToolLimitsResponse:
        await self._user(user_id)
        unknown = sorted(set(body.tools) - set(TOOLS))
        if unknown:
            raise BadRequestException(f"não há ferramentas com estes nomes: {', '.join(unknown)}")
        chosen = dict(body.tools) | ({rates.EVERY: body.every} if body.every else {})
        await self.limits.replace(
            user_id,
            [ToolLimit(user_id=user_id, tool_name=n, **r.model_dump()) for n, r in chosen.items()],
        )
        await self.db.commit()
        return await self.get(user_id)

    async def reset(self, user_id: uuid.UUID) -> ToolLimitsResponse:
        """Back to the defaults: this user follows the settings again."""
        return await self.update(user_id, UpdateToolLimitsRequest())


def get_tool_limit_service(db: DbSession, settings: SettingsDep) -> ToolLimitService:
    return ToolLimitService(db, settings)


def workspace_file(settings: Settings, user: User, area: str, path: str):
    """One of the user's files in any area (open_file shows it): the path to serve."""
    from src.agents import workspace

    if not workspace.AREA.match(area):
        raise BadRequestException("área inválida")
    try:
        return workspace.file_path(workspace.area_dir(settings, user.id, area), path)
    except workspace.WorkspaceError as e:
        raise NotFoundException(str(e)) from e
