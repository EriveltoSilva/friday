import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ChatResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    pinned: bool
    project_id: uuid.UUID | None
    created_at: dt.datetime
    updated_at: dt.datetime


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
    created_at: dt.datetime


class ChatQuery(BaseModel):
    project_id: uuid.UUID | None = None  # only the conversations of this project


class CreateChatRequest(BaseModel):
    title: str | None = Field(None, max_length=200)
    project_id: uuid.UUID | None = None


class PatchChatRequest(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    pinned: bool | None = None
    project_id: uuid.UUID | None = None  # sent as null: the conversation leaves its project


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)


class SaveVoiceTurnRequest(BaseModel):
    user: str = Field("", max_length=50_000)  # empty when the assistant spoke unasked
    assistant: str = Field(min_length=1, max_length=100_000)


class VoiceTurnResponse(BaseModel):
    messages: list[MessageResponse]
    title: str


class ChatModelResponse(BaseModel):
    id: str
    name: str
    description: str
    available: bool
