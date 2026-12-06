import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class AgentSummary(BaseModel):
    """One line of the agents panel."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chat_id: uuid.UUID | None
    parent_id: uuid.UUID | None
    kind: str
    title: str
    status: str
    progress: str
    pending: dict | None
    files: list[dict]
    steps: int
    tokens: int
    error: str | None
    created_at: dt.datetime
    ended_at: dt.datetime | None


class AgentResponse(AgentSummary):
    brief: str
    report: str
    model: str | None
    effort: str
    review: bool


class AnswerAgentRequest(BaseModel):
    approve: bool


class TellAgentRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    body: str
    chat_id: uuid.UUID | None
    read_at: dt.datetime | None
    created_at: dt.datetime
    kind: str = ""
    silent: bool = False  # quiet hours ("não incomodar"): no toast, no voice


class ScheduledJobResponse(BaseModel):
    id: uuid.UUID
    title: str
    prompt: str
    kind: str
    when: str  # in words: "nos dias úteis às 08:00"
    paused: bool
    next_run_at: dt.datetime | None
    last_run_at: dt.datetime | None
    last_status: str | None  # its last agent's
    last_error: str | None


class PatchScheduledJobRequest(BaseModel):
    paused: bool | None = None
