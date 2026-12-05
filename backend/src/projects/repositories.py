import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.projects.models import Project


class ProjectRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_owned(self, project_id: uuid.UUID, user_id: uuid.UUID) -> Project | None:
        project = await self.db.get(Project, project_id)
        return project if project and project.user_id == user_id else None

    async def list_for_user(self, user_id: uuid.UUID) -> list[Project]:
        query = (
            select(Project).where(Project.user_id == user_id).order_by(Project.updated_at.desc())
        )
        return list((await self.db.scalars(query)).all())

    def add(self, project: Project) -> None:
        self.db.add(project)

    async def delete(self, project: Project) -> None:
        await self.db.delete(project)
