"""GET  /agents?chat_id=              my background agents (the panel), newest first
GET  /agents/{id}                     one, with its brief and report
POST /agents/{id}/stop                stop it
POST /agents/{id}/answer   {approve}  the yes (or no) it waits for
POST /agents/{id}/tell     {message}  tell it something (a finished one carries on)
GET  /agents/{id}/files/{path}        a file it made (download)
GET  /agents/{id}/zip                 its whole folder
GET  /notifications                   what happened while I was away
POST /notifications/read              all read; /notifications/{id}/read: one
GET  /scheduled-jobs                  my scheduled jobs (made by asking the agent)
PATCH /scheduled-jobs/{id}  {paused}  pause or resume one
POST /scheduled-jobs/{id}/run         run it now
DELETE /scheduled-jobs/{id}
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, Response

from src.core.security import CurrentUser
from src.jobs.schemas import (
    AgentResponse,
    AgentSummary,
    AnswerAgentRequest,
    NotificationResponse,
    PatchScheduledJobRequest,
    ScheduledJobResponse,
    TellAgentRequest,
)
from src.jobs.services import AgentService, get_agent_service

router = APIRouter(tags=["agents"])
Service = Annotated[AgentService, Depends(get_agent_service)]


@router.get("/agents")
async def my_agents(
    user: CurrentUser, service: Service, chat_id: uuid.UUID | None = None
) -> list[AgentSummary]:
    return await service.mine(user, chat_id)


@router.get("/agents/{agent_id}")
async def one_agent(agent_id: uuid.UUID, user: CurrentUser, service: Service) -> AgentResponse:
    return await service.get(user, agent_id)


@router.post("/agents/{agent_id}/stop")
async def stop_agent(agent_id: uuid.UUID, user: CurrentUser, service: Service) -> AgentResponse:
    return await service.stop(user, agent_id)


@router.post("/agents/{agent_id}/answer")
async def answer_agent(
    agent_id: uuid.UUID, body: AnswerAgentRequest, user: CurrentUser, service: Service
) -> AgentResponse:
    return await service.answer(user, agent_id, body)


@router.post("/agents/{agent_id}/tell")
async def tell_agent(
    agent_id: uuid.UUID, body: TellAgentRequest, user: CurrentUser, service: Service
) -> AgentResponse:
    return await service.tell(user, agent_id, body)


@router.get("/agents/{agent_id}/files/{path:path}")
async def agent_file(
    agent_id: uuid.UUID, path: str, user: CurrentUser, service: Service
) -> FileResponse:
    file = await service.file(user, agent_id, path)
    return FileResponse(file, filename=file.name)  # a download, never shown as a page here


@router.get("/agents/{agent_id}/zip")
async def agent_zip(agent_id: uuid.UUID, user: CurrentUser, service: Service) -> Response:
    data, name = await service.zip(user, agent_id)
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/notifications")
async def my_notifications(user: CurrentUser, service: Service) -> list[NotificationResponse]:
    return await service.notifications(user)


@router.post("/notifications/read", status_code=204)
async def read_all(user: CurrentUser, service: Service) -> None:
    await service.read(user, None)


@router.post("/notifications/{notification_id}/read", status_code=204)
async def read_one(notification_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.read(user, notification_id)


@router.get("/scheduled-jobs")
async def my_jobs(user: CurrentUser, service: Service) -> list[ScheduledJobResponse]:
    return await service.jobs(user)


@router.patch("/scheduled-jobs/{job_id}")
async def patch_job(
    job_id: uuid.UUID, body: PatchScheduledJobRequest, user: CurrentUser, service: Service
) -> ScheduledJobResponse:
    return await service.patch_job(user, job_id, body)


@router.post("/scheduled-jobs/{job_id}/run")
async def run_job(job_id: uuid.UUID, user: CurrentUser, service: Service) -> ScheduledJobResponse:
    return await service.run_job(user, job_id)


@router.delete("/scheduled-jobs/{job_id}", status_code=204)
async def delete_job(job_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.delete_job(user, job_id)
