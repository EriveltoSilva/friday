import datetime as dt
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.chats.models import Chat
from src.projects.models import Project


class ProjectRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_owned(self, project_id: uuid.UUID, user_id: uuid.UUID) -> Project | None:
        project = await self.db.get(Project, project_id)
        return project if project and project.user_id == user_id else None

    async def list_for_user(self, user_id: uuid.UUID) -> list[tuple[Project, dt.datetime]]:
        """Each project with its last activity (it, or its latest conversation), latest first."""
        last_chat = func.max(Chat.updated_at)
        query = (
            select(Project, last_chat)
            .outerjoin(Chat, Chat.project_id == Project.id)
            .where(Project.user_id == user_id)
            .group_by(Project.id)
        )
        rows = [
            (p, max(p.updated_at, last or p.updated_at)) for p, last in await self.db.execute(query)
        ]
        return sorted(rows, key=lambda r: r[1], reverse=True)

    async def last_activity(self, project: Project) -> dt.datetime:
        query = select(func.max(Chat.updated_at)).where(Chat.project_id == project.id)
        last = await self.db.scalar(query)
        return max(project.updated_at, last or project.updated_at)

    def add(self, project: Project) -> None:
        self.db.add(project)

    async def delete(self, project: Project) -> None:
        await self.db.delete(project)
