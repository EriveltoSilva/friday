import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PersonaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None  # None: the built-in persona (nothing saved yet)
    version: int
    content: str
    rules: str
    active: bool
    created_at: dt.datetime | None


class UpdatePersonaRequest(BaseModel):
    content: str = Field(min_length=20, max_length=20_000)
    rules: str = Field("", max_length=20_000)


class ToolRate(BaseModel):
    per_minute: int = Field(ge=0, le=10_000)  # 0: no limit
    per_hour: int = Field(ge=0, le=100_000)


class ToolLimitSummary(ToolRate):
    name: str  # a tool, or "*": every tool without a limit of its own
    source: Literal["user", "settings"]  # this user's own (the admin's), or the defaults
    shared: bool  # it follows the limit for every tool


class ToolLimitsResponse(BaseModel):
    """How often one user may run each tool (GET /admin/users/{id}/tool-limits)."""

    every: ToolLimitSummary
    tools: list[ToolLimitSummary]


class UpdateToolLimitsRequest(BaseModel):
    """This user's own limits; whatever is left out follows the defaults."""

    every: ToolRate | None = None
    tools: dict[str, ToolRate] = Field(default_factory=dict, max_length=200)
