"""GET   /admin/users                        everyone, oldest first (administrators only)
PATCH /admin/users/{id} {role?, is_active?}  change a role; deactivate (their tokens stop at once)

GET   /me/settings                          my preferences, defaults included
PATCH /me/settings {voice_mode?, wake_word?, wake_name?, talk_shortcut?, learn_skills?}
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from src.core.security import AdminUser, CurrentUser
from src.identity.schemas import (
    PatchSettingsRequest,
    PatchUserRequest,
    SettingsResponse,
    UserSummary,
)
from src.identity.services import (
    SettingsService,
    UserAdminService,
    get_settings_service,
    get_user_admin_service,
)

admin_router = APIRouter(prefix="/admin/users", tags=["admin"])
Service = Annotated[UserAdminService, Depends(get_user_admin_service)]
settings_router = APIRouter(prefix="/me/settings", tags=["settings"])
MySettings = Annotated[SettingsService, Depends(get_settings_service)]


@admin_router.get("")
async def list_users(admin: AdminUser, service: Service) -> list[UserSummary]:
    return await service.list_users()


@admin_router.patch("/{user_id}")
async def patch_user(
    user_id: uuid.UUID, body: PatchUserRequest, admin: AdminUser, service: Service
) -> UserSummary:
    return await service.patch_user(admin, user_id, body)


@settings_router.get("")
async def get_settings(user: CurrentUser, service: MySettings) -> SettingsResponse:
    return await service.get(user)


@settings_router.patch("")
async def patch_settings(
    body: PatchSettingsRequest, user: CurrentUser, service: MySettings
) -> SettingsResponse:
    return await service.patch(user, body)
