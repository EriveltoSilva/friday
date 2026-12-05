"""Projects: a user's conversations grouped by subject, with shared instructions.

Deleting a project keeps its conversations; they just leave the project.
"""

import datetime as dt
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import DbSession
from src.core.exceptions import NotFoundException
from src.identity.models import User
from src.projects.models import Project
from src.projects.repositories import ProjectRepository
from src.projects.schemas import CreateProjectRequest, PatchProjectRequest, ProjectResponse


def _response(project: Project, last_activity: dt.datetime | None = None) -> ProjectResponse:
    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        instructions=project.instructions,
        pinned=project.pinned,
        created_at=project.created_at,
        updated_at=project.updated_at,
        last_activity=last_activity or project.updated_at,
    )


class ProjectService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectRepository(db)

    async def _own(self, user: User, project_id: uuid.UUID) -> Project:
        project = await self.projects.get_owned(project_id, user.id)
        if not project:
            raise NotFoundException("projeto não encontrado")
        return project

    async def list_projects(self, user: User) -> list[ProjectResponse]:
        return [_response(p, last) for p, last in await self.projects.list_for_user(user.id)]

    async def create_project(self, user: User, body: CreateProjectRequest) -> ProjectResponse:
        project = Project(
            user_id=user.id,
            name=body.name.strip(),
            description=body.description.strip(),
            instructions=body.instructions.strip(),
        )
        self.projects.add(project)
        await self.db.commit()
        await self.db.refresh(project)
        return _response(project)

    async def get_project(self, user: User, project_id: uuid.UUID) -> ProjectResponse:
        project = await self._own(user, project_id)
        return _response(project, await self.projects.last_activity(project))

    async def patch_project(
        self, user: User, project_id: uuid.UUID, body: PatchProjectRequest
    ) -> ProjectResponse:
        project = await self._own(user, project_id)
        for field, value in body.model_dump(exclude_none=True).items():
            setattr(project, field, value.strip() if isinstance(value, str) else value)
        await self.db.commit()
        await self.db.refresh(project)
        return _response(project, await self.projects.last_activity(project))

    async def delete_project(self, user: User, project_id: uuid.UUID) -> None:
        await self.projects.delete(await self._own(user, project_id))
        await self.db.commit()


def get_project_service(db: DbSession) -> ProjectService:
    return ProjectService(db)
