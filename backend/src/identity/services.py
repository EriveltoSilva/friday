"""Managing the users (administrators only)."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import DbSession
from src.core.exceptions import BadRequestException, NotFoundException
from src.identity.enums import UserRole
from src.identity.models import User
from src.identity.repositories import UserRepository
from src.identity.schemas import PatchUserRequest, UserSummary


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
        await self.db.commit()
        await self.db.refresh(user)
        return UserSummary.model_validate(user)


def get_user_admin_service(db: DbSession) -> UserAdminService:
    return UserAdminService(db)
