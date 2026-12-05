import datetime as dt
import uuid

from pydantic import BaseModel, Field


class CreateWebTokenRequest(BaseModel):
    chat_id: uuid.UUID | None = None  # the conversation the voice continues


class VoiceTokenResponse(BaseModel):
    token: str
    model: str
    expires: dt.datetime


class RunVoiceToolRequest(BaseModel):
    name: str = Field(max_length=64)
    args: dict = Field(default_factory=dict)
    chat_id: uuid.UUID | None = None


class VoiceToolResponse(BaseModel):
    result: dict  # goes back to the voice model as the function response
