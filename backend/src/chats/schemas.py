import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PendingConfirmation(BaseModel):
    """An irreversible tool waiting for the user's yes or no."""

    tool_call_id: uuid.UUID
    name: str
    label: str
    text: str  # what the answer had said before it stopped to ask


class ChatResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    pinned: bool
    project_id: uuid.UUID | None
    model: str | None  # None: the default model
    kind: str = "chat"  # "intro": the welcome chat (agents/intro.py)
    created_at: dt.datetime
    updated_at: dt.datetime
    pending: PendingConfirmation | None = None  # only in GET /chats/{id}


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    sources: list[dict]
    voice: bool
    model: str | None
    tokens: int | None
    ms: int | None
    tool_calls: list[dict]  # [{"name", "status", "label"}]
    rating: int | None = None  # -1, 1: the user's thumbs on an answer
    created_at: dt.datetime


class RateMessageRequest(BaseModel):
    rating: int = Field(ge=-1, le=1)  # 1 good, -1 bad, 0 taken back


class ChatQuery(BaseModel):
    project_id: uuid.UUID | None = None  # only the conversations of this project


class CreateChatRequest(BaseModel):
    title: str | None = Field(None, max_length=200)
    project_id: uuid.UUID | None = None
    model: str | None = Field(None, max_length=64)


class PatchChatRequest(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    pinned: bool | None = None
    project_id: uuid.UUID | None = None  # sent as null: the conversation leaves its project
    model: str | None = Field(None, max_length=64)  # sent as null: back to the default model


IfBusy = Literal["queue", "cancel", "reject"]


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)
    # while a previous answer is still running: wait for it, stop it, or give up (409)
    if_busy: IfBusy = "queue"


class RetryAnswerRequest(BaseModel):
    if_busy: IfBusy = "queue"


class ConfirmToolCallRequest(BaseModel):
    approve: bool


class SaveVoiceTurnRequest(BaseModel):
    user: str = Field("", max_length=50_000)  # empty when the assistant spoke unasked
    assistant: str = Field(min_length=1, max_length=100_000)


class EndVoiceCallRequest(BaseModel):
    started_at: dt.datetime | None = None  # the call's turns are the voice ones since then


class VoiceTurnResponse(BaseModel):
    messages: list[MessageResponse]
    title: str


class ChatModelResponse(BaseModel):
    id: str
    name: str
    description: str
    available: bool  # its provider's key is set on the server
    default: bool  # what a conversation uses until it chooses


class PcEngines(BaseModel):
    online: bool  # the desktop app is connected (paired PC)
    name: str | None
    engines: list[str]  # installed on it: claude, codex


class EnginesResponse(BaseModel):
    """The agents for complex tasks (agents/engines.py) and where each can run."""

    names: dict[str, str]  # claude -> Claude Code
    pc: PcEngines
    server: list[str]  # the server's (an image with them, and docker)
    server_enabled: bool  # false: the administrator turned it off here (BAIO_ENGINES_ENABLED)


class WorkspaceFileSummary(BaseModel):
    """A file in the conversation's work folder (what the agent wrote there)."""

    path: str
    bytes: int
