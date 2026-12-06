import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SkillSummary(BaseModel):
    id: uuid.UUID
    scope: str
    slug: str
    name: str
    description: str
    status: str
    origin: str
    current_version: int
    uses: int
    last_used_at: dt.datetime | None
    updated_at: dt.datetime
    signed: bool = True  # organisation ones: the current version's signature is valid
    proposed: bool = False  # proposed to the organisation, waiting for an administrator


class SkillVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    name: str
    description: str
    body: str
    files: dict[str, str]
    required_tools: list[str]
    max_risk: str
    source: str | None
    created_at: dt.datetime


class SkillResponse(SkillSummary):
    body: str
    files: list[str]
    versions: list[SkillVersionResponse]


class WriteSkillRequest(BaseModel):
    name: str = Field(min_length=3, max_length=60)
    description: str = Field(min_length=8, max_length=200)
    body: str = Field(min_length=20, max_length=6000)


class PatchSkillRequest(BaseModel):
    name: str | None = Field(None, min_length=3, max_length=60)
    description: str | None = Field(None, min_length=8, max_length=200)
    body: str | None = Field(None, min_length=20, max_length=6000)
    status: Literal["active", "archived"] | None = None


class ProposalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    chat_id: uuid.UUID | None
    message_id: uuid.UUID | None
    target_skill_id: uuid.UUID | None
    name: str
    description: str
    body: str
    tools: list[dict] = []  # [{"name", "risk"}] the steps refer to
    current_body: str | None = None  # an update: the steps as they are now
    proposed_by: str | None = None  # organisation queue: who proposed it
    status: str
    created_at: dt.datetime
    expires_at: dt.datetime


class ApproveProposalRequest(BaseModel):
    """Approve as it is, or edited first ("Editar e aprovar")."""

    name: str | None = Field(None, min_length=3, max_length=60)
    description: str | None = Field(None, min_length=8, max_length=200)
    body: str | None = Field(None, min_length=20, max_length=6000)


class InstallSkillRequest(BaseModel):
    source: str = Field(min_length=3, max_length=400)
    pick: str | None = Field(None, max_length=80)  # which one, when a repository has several


class InstallResponse(BaseModel):
    installed: list[SkillSummary] = []
    choices: list[str] = []  # the repository has several: say which
