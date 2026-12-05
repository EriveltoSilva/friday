"""GET    /projects                             my projects, latest activity first
POST   /projects     {name, description?, instructions?}
GET    /projects/{id}
PATCH  /projects/{id} {name?, description?, instructions?, pinned?}
DELETE /projects/{id}                        its conversations stay, outside any project

A conversation joins a project with POST/PATCH /chats {project_id}.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from src.core.security import CurrentUser
from src.projects.schemas import CreateProjectRequest, PatchProjectRequest, ProjectResponse
from src.projects.services import ProjectService, get_project_service

router = APIRouter(prefix="/projects", tags=["projects"])
Service = Annotated[ProjectService, Depends(get_project_service)]


@router.get("")
async def list_projects(user: CurrentUser, service: Service) -> list[ProjectResponse]:
    return await service.list_projects(user)


@router.post("", status_code=201)
async def create_project(
    body: CreateProjectRequest, user: CurrentUser, service: Service
) -> ProjectResponse:
    return await service.create_project(user, body)


@router.get("/{project_id}")
async def get_project(
    project_id: uuid.UUID, user: CurrentUser, service: Service
) -> ProjectResponse:
    return await service.get_project(user, project_id)


@router.patch("/{project_id}")
async def patch_project(
    project_id: uuid.UUID, body: PatchProjectRequest, user: CurrentUser, service: Service
) -> ProjectResponse:
    return await service.patch_project(user, project_id, body)


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.delete_project(user, project_id)
