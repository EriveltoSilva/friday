"""Managing the users (administrators only), and each user's own preferences."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import DbSession
from src.core.exceptions import BadRequestException, NotFoundException
from src.identity.enums import UserRole
from src.identity.models import User
from src.identity.repositories import SettingsRepository, UserRepository
from src.identity.schemas import (
    PatchSettingsRequest,
    PatchUserRequest,
    SettingsResponse,
    UserSummary,
)


class UserAdminService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.users = UserRepository(db)

    async def list_users(self) -> list[UserSummary]:
        return [UserSummary.model_validate(u) for u in await self.users.list_all()]

    async def patch_user(
        self, admin: User, user_id: uuid.UUID, body: PatchUserRequest
    ) -> UserSummary:
        user = await self.users.get(user_id)
        if not user:
            raise NotFoundException("utilizador não encontrado")
        # an admin can't lock themselves out (someone must stay able to undo it)
        if user.id == admin.id and (
            body.is_active is False or (body.role and body.role != UserRole.ADMIN)
        ):
            raise BadRequestException("não podes tirar a ti próprio o acesso de administrador")
        if body.role is not None:
            user.role = body.role
        if body.is_active is not None:
            user.is_active = body.is_active
        if body.department is not None:
            user.department = " ".join(body.department.split())
        await self.db.commit()
        await self.db.refresh(user)
        return UserSummary.model_validate(user)


def get_user_admin_service(db: DbSession) -> UserAdminService:
    return UserAdminService(db)


async def user_settings(db: AsyncSession, user_id: uuid.UUID) -> SettingsResponse:
    """A user's preferences with the defaults (for other modules: the agent, voice)."""
    return SettingsResponse.model_validate(await SettingsRepository(db).data(user_id))


class SettingsService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.settings = SettingsRepository(db)

    async def get(self, user: User) -> SettingsResponse:
        return await user_settings(self.db, user.id)

    async def patch(self, user: User, body: PatchSettingsRequest) -> SettingsResponse:
        data = await self.settings.data(user.id)
        data.update(body.model_dump(exclude_unset=True, exclude_none=True))
        merged = SettingsResponse.model_validate(data)  # validates the whole, defaults kept out
        await self.settings.save(user.id, data)
        await self.db.commit()
        return merged


def get_settings_service(db: DbSession) -> SettingsService:
    return SettingsService(db)
