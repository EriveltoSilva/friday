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


class UsageTotals(BaseModel):
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    errors: int = 0
    first_ms: int | None = None  # the average time to the first word
    ms: int | None = None  # the average duration


class UsageRow(UsageTotals):
    key: str  # a user's id, a model, a day (YYYY-MM-DD) or a department
    label: str = ""
    department: str = ""
    month_cost: float = 0.0  # this calendar month (the budgets are monthly)
    budget: float = 0.0  # 0: none
    over: str = ""  # "", "near" (80% or more) or "over"


class UsageReportResponse(BaseModel):
    days: int
    total: UsageTotals
    by_user: list[UsageRow]
    by_model: list[UsageRow]
    by_day: list[UsageRow]
    by_department: list[UsageRow]
    warnings: list[str]


class ToolStatsRow(BaseModel):
    tool: str
    calls: int
    errors: int
    refused: int  # the user said no, or a rule refused it
    cancelled: int
    asked: int  # needed the user's yes
    error_rate: float
    avg_ms: int | None


class ModelStatsRow(BaseModel):
    model: str
    runs: int
    ok: int
    errors: int
    limits: int  # stopped by a run limit (steps, time, tokens)
    cancelled: int
    up: int
    down: int
    avg_ms: int | None
    avg_tokens: int | None
    first_ms: int | None  # until the first word (tbl_model_usage)


class QualityStatsResponse(BaseModel):
    days: int
    runs: int
    rated: int
    up: int
    down: int
    satisfaction: float | None  # 👍 / rated
    tools: list[ToolStatsRow]
    models: list[ModelStatsRow]


class RunSummary(BaseModel):
    id: uuid.UUID
    user: str
    chat_id: uuid.UUID
    model: str
    status: str
    outcome: str | None
    rating: int | None
    steps: int
    tokens: int
    duration_ms: int | None
    tools: int
    started_at: dt.datetime


class RunEvent(BaseModel):
    at: dt.datetime
    kind: Literal["model", "tool"]
    name: str  # the model or the tool
    status: str  # ok | error, or the tool call's status
    ms: int | None
    tokens_in: int | None = None
    tokens_out: int | None = None
    risk: str | None = None
    arguments: dict | None = None  # redacted: no typed text, keys or personal data
    error: str | None = None
    confirmed: bool | None = None


class RunDetailResponse(BaseModel):
    run: RunSummary
    error: str | None
    sealed: bool  # its last state is in the audit chain
    events: list[RunEvent]


class AuditCheckResponse(BaseModel):
    ok: bool
    entries: int
    checked: int
    chain: list[dict]
    modified: list[dict]
    unaudited: list[dict]
    deleted: int
    legacy: int  # ended before the audit existed
    at: str
