import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class BriefAction(BaseModel):
    """What the user can do about an item, from its card (or by asking)."""

    kind: str  # open_chat | open_url | open_jobs | open_skills
    label: str
    target: str = ""  # the chat or agent id, or the address


class BriefItem(BaseModel):
    """One fact of the day, with where it came from (`id`: kind:ref, for brief_item)."""

    id: str
    title: str
    when: str = ""  # "09:30", "ontem"
    who: str = ""
    detail: str = ""
    important: bool = False
    action: BriefAction | None = None


class BriefSection(BaseModel):
    key: str
    title: str
    items: list[BriefItem] = Field(default_factory=list)
    error: str = ""  # "não consegui ler o X": the rest of the brief goes on


class BriefResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    day: dt.date
    kind: str = "day"  # day | evening
    status: str
    sections: list[BriefSection]
    text: str
    spoken: str
    model: str
    created_at: dt.datetime
    updated_at: dt.datetime


class BriefSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: dt.date
    status: str
    items: int
    updated_at: dt.datetime


class ReminderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str
    due_at: dt.datetime
    done_at: dt.datetime | None
    cancelled: bool
    chat_id: uuid.UUID | None


class ActivityItem(BaseModel):
    id: str  # kind:ref, like a brief item
    kind: str  # agent | job | confirm | skill | reminder | error
    title: str
    status: str = ""
    detail: str = ""
    at: dt.datetime | None = None  # started, next run, due
    chat_id: uuid.UUID | None = None


class ActivityResponse(BaseModel):
    """Everything running, or that ran, on the user's behalf (GET /me/activity)."""

    running: list[ActivityItem]  # background agents at work
    waiting: list[ActivityItem]  # confirmations, agents and procedures waiting for the user
    upcoming: list[ActivityItem]  # scheduled jobs and reminders, next first
    recent: list[ActivityItem]  # finished in the last day
    errors: list[ActivityItem]  # failed in the last day
