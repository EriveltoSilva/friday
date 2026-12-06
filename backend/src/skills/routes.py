"""GET    /skills?status=                 my procedures (active | archived)
GET    /skills/org                     the organisation's
GET    /skills/{id}                    one, with its steps and versions
POST   /skills {name, description, body}          write one
PATCH  /skills/{id} {name?, description?, body?, status?}   edit (a new version), archive
DELETE /skills/{id}
POST   /skills/{id}/propose            propose it to the organisation

GET    /skills/proposals?chat_id=      what the agent learned, waiting for my yes
POST   /skills/proposals/{id}/approve {name?, description?, body?}   save it (maybe edited)
POST   /skills/proposals/{id}/reject   discard it

Administrators:
GET    /admin/skills/queue             procedures proposed to the organisation
POST   /admin/skills/queue/{id}/approve {name?, description?, body?}   approve and sign
POST   /admin/skills/queue/{id}/reject
PATCH  /admin/skills/{id} {…}          edit or archive an organisation procedure
POST   /admin/skills/install {source, pick?}      from GitHub or skills.sh
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends

from src.core.security import AdminUser, CurrentUser
from src.skills.schemas import (
    ApproveProposalRequest,
    InstallResponse,
    InstallSkillRequest,
    PatchSkillRequest,
    ProposalResponse,
    SkillResponse,
    SkillSummary,
    WriteSkillRequest,
)
from src.skills.services import SkillService, get_skill_service

router = APIRouter(prefix="/skills", tags=["skills"])
admin_router = APIRouter(prefix="/admin/skills", tags=["admin"])
Service = Annotated[SkillService, Depends(get_skill_service)]


@router.get("")
async def list_skills(
    user: CurrentUser, service: Service, status: Literal["active", "archived"] | None = None
) -> list[SkillSummary]:
    return await service.list_mine(user, status)


@router.get("/org")
async def list_org_skills(_: CurrentUser, service: Service) -> list[SkillSummary]:
    return await service.list_org()


@router.get("/proposals")
async def list_proposals(
    user: CurrentUser, service: Service, chat_id: uuid.UUID | None = None
) -> list[ProposalResponse]:
    return await service.pending(user, chat_id)


@router.post("/proposals/{proposal_id}/approve")
async def approve_proposal(
    proposal_id: uuid.UUID,
    user: CurrentUser,
    service: Service,
    body: ApproveProposalRequest | None = None,
) -> SkillResponse:
    return await service.approve(user, proposal_id, body or ApproveProposalRequest())


@router.post("/proposals/{proposal_id}/reject", status_code=204)
async def reject_proposal(proposal_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.reject(user, proposal_id)


@router.get("/{skill_id}")
async def get_skill(skill_id: uuid.UUID, user: CurrentUser, service: Service) -> SkillResponse:
    return await service.get(user, skill_id)


@router.post("", status_code=201)
async def create_skill(
    body: WriteSkillRequest, user: CurrentUser, service: Service
) -> SkillResponse:
    return await service.create(user, body)


@router.patch("/{skill_id}")
async def patch_skill(
    skill_id: uuid.UUID, body: PatchSkillRequest, user: CurrentUser, service: Service
) -> SkillResponse:
    return await service.patch(user, skill_id, body)


@router.delete("/{skill_id}", status_code=204)
async def delete_skill(skill_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.delete(user, skill_id)


@router.post("/{skill_id}/propose", status_code=201)
async def propose_skill(
    skill_id: uuid.UUID, user: CurrentUser, service: Service
) -> ProposalResponse:
    return await service.propose_to_org(user, skill_id)


@admin_router.get("/queue")
async def org_queue(_: AdminUser, service: Service) -> list[ProposalResponse]:
    return await service.org_queue()


@admin_router.post("/queue/{proposal_id}/approve")
async def approve_org(
    proposal_id: uuid.UUID,
    admin: AdminUser,
    service: Service,
    body: ApproveProposalRequest | None = None,
) -> SkillResponse:
    return await service.approve_org(admin, proposal_id, body or ApproveProposalRequest())


@admin_router.post("/queue/{proposal_id}/reject", status_code=204)
async def reject_org(proposal_id: uuid.UUID, admin: AdminUser, service: Service) -> None:
    await service.reject_org(admin, proposal_id)


@admin_router.patch("/{skill_id}")
async def patch_org_skill(
    skill_id: uuid.UUID, body: PatchSkillRequest, admin: AdminUser, service: Service
) -> SkillResponse:
    return await service.patch_org(admin, skill_id, body)


@admin_router.post("/install")
async def install_skill(
    body: InstallSkillRequest, admin: AdminUser, service: Service
) -> InstallResponse:
    return await service.install(admin, body)
