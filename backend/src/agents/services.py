"""The persona and the organisation's rules (administrators only).

Every edit is a new version, active at once; any earlier version can be made active
again. With nothing saved, the agent uses the built-in persona (prompts.PERSONA).
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.models import Persona
from src.agents.prompts import PERSONA
from src.agents.repositories import PersonaRepository
from src.agents.schemas import PersonaResponse, UpdatePersonaRequest
from src.core.database import DbSession
from src.core.exceptions import NotFoundException
from src.identity.models import User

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
