"""GET  /admin/persona                      every version, newest first (the active one marked)
PUT  /admin/persona {content, rules}     a new version, active at once
POST /admin/persona/{id}/activate        make an earlier version active again
POST /admin/persona/built-in/activate    back to the built-in persona
(administrators only)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from src.agents.schemas import PersonaResponse, UpdatePersonaRequest
from src.agents.services import PersonaService, get_persona_service
from src.core.security import AdminUser

admin_router = APIRouter(prefix="/admin/persona", tags=["admin"])
Service = Annotated[PersonaService, Depends(get_persona_service)]


@admin_router.get("")
async def list_versions(admin: AdminUser, service: Service) -> list[PersonaResponse]:
    return await service.list_versions()


@admin_router.put("")
async def update_persona(
    body: UpdatePersonaRequest, admin: AdminUser, service: Service
) -> PersonaResponse:
    return await service.update(admin, body)


@admin_router.post("/built-in/activate")
async def use_built_in(admin: AdminUser, service: Service) -> PersonaResponse:
    return await service.use_built_in()


@admin_router.post("/{persona_id}/activate")
async def activate(persona_id: uuid.UUID, admin: AdminUser, service: Service) -> PersonaResponse:
    return await service.activate(persona_id)
