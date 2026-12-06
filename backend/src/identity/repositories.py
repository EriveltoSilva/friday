import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.identity.models import User, UserSettings


class UserRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, user_id: uuid.UUID) -> User | None:
        return await self.db.get(User, user_id)

    async def get_by_username(self, username: str) -> User | None:
        return await self.db.scalar(select(User).where(User.username == username))

    async def get_by_email(self, email: str) -> User | None:
        return await self.db.scalar(select(User).where(User.email == email))

    async def get_by_login(self, login: str) -> User | None:
        """By username or email."""
        return await self.db.scalar(
            select(User).where(or_(User.username == login, User.email == login))
        )

    def add(self, user: User) -> None:
        self.db.add(user)

    async def list_all(self) -> list[User]:
        return list((await self.db.scalars(select(User).order_by(User.created_at))).all())


class SettingsRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, user_id: uuid.UUID) -> UserSettings | None:
        return await self.db.get(UserSettings, user_id)

    async def data(self, user_id: uuid.UUID) -> dict:
        row = await self.get(user_id)
        return dict(row.data) if row else {}

    async def save(self, user_id: uuid.UUID, data: dict) -> None:
        row = await self.get(user_id)
        if row:
            row.data = data
        else:
            self.db.add(UserSettings(user_id=user_id, data=data))
