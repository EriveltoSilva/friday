"""GET  /admin/persona                      every version, newest first (the active one marked)
PUT  /admin/persona {content, rules}     a new version, active at once
POST /admin/persona/{id}/activate        make an earlier version active again
POST /admin/persona/built-in/activate    back to the built-in persona
GET    /admin/users/{id}/tool-limits                 how often that user may run each tool
PUT    /admin/users/{id}/tool-limits {every, tools}  their own limits (0: no limit)
DELETE /admin/users/{id}/tool-limits                 back to the defaults (the settings)
(administrators only)

GET    /me/files?area=&path=      one of my files, in any conversation, project or agent (open_file)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from src.agents.schemas import (
    PersonaResponse,
    ToolLimitsResponse,
    UpdatePersonaRequest,
    UpdateToolLimitsRequest,
)
from src.agents.services import (
    PersonaService,
    ToolLimitService,
    get_persona_service,
    get_tool_limit_service,
    workspace_file,
)
from src.core.config import SettingsDep
from src.core.security import AdminUser, CurrentUser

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


limits_admin_router = APIRouter(prefix="/admin/users/{user_id}/tool-limits", tags=["admin"])
Limits = Annotated[ToolLimitService, Depends(get_tool_limit_service)]


@limits_admin_router.get("")
async def get_tool_limits(
    user_id: uuid.UUID, admin: AdminUser, service: Limits
) -> ToolLimitsResponse:
    return await service.get(user_id)


@limits_admin_router.put("")
async def update_tool_limits(
    user_id: uuid.UUID, body: UpdateToolLimitsRequest, admin: AdminUser, service: Limits
) -> ToolLimitsResponse:
    return await service.update(user_id, body)


@limits_admin_router.delete("")
async def reset_tool_limits(
    user_id: uuid.UUID, admin: AdminUser, service: Limits
) -> ToolLimitsResponse:
    return await service.reset(user_id)


files_router = APIRouter(prefix="/me/files", tags=["files"])


@files_router.get("")
async def my_file(area: str, path: str, user: CurrentUser, settings: SettingsDep) -> FileResponse:
    file = workspace_file(settings, user, area, path)
    return FileResponse(file, filename=file.name)  # a download, never shown as a page here
