"""GET   /admin/users                        everyone, oldest first (administrators only)
PATCH /admin/users/{id} {role?, is_active?}  change a role; deactivate (their tokens stop at once)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from src.core.security import AdminUser
from src.identity.schemas import PatchUserRequest, UserSummary
from src.identity.services import UserAdminService, get_user_admin_service

admin_router = APIRouter(prefix="/admin/users", tags=["admin"])
Service = Annotated[UserAdminService, Depends(get_user_admin_service)]


@admin_router.get("")
async def list_users(admin: AdminUser, service: Service) -> list[UserSummary]:
    return await service.list_users()


@admin_router.patch("/{user_id}")
async def patch_user(
    user_id: uuid.UUID, body: PatchUserRequest, admin: AdminUser, service: Service
) -> UserSummary:
    return await service.patch_user(admin, user_id, body)
