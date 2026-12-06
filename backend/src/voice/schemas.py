import datetime as dt
import uuid

from pydantic import BaseModel, Field


class CreateWebTokenRequest(BaseModel):
    chat_id: uuid.UUID | None = None  # the conversation the voice continues


class VoiceTokenResponse(BaseModel):
    token: str
    model: str
    expires: dt.datetime
    # tools that take seconds: the client runs them without holding the conversation
    slow: list[str] = Field(default_factory=list)


class RunVoiceToolRequest(BaseModel):
    name: str = Field(max_length=64)
    args: dict = Field(default_factory=dict)
    chat_id: uuid.UUID | None = None
    # what the client heard the user say last (its own transcription, never the model's):
    # the answer to a confirmation (agents/voice.py)
    heard: str = Field("", max_length=500)


class ConfirmVoiceToolRequest(BaseModel):
    approve: bool  # Aprovo / Nego, pressed on the screen
    chat_id: uuid.UUID | None = None


class VoiceToolResponse(BaseModel):
    result: dict  # goes back to the voice model as the function response


class TranscriptionResponse(BaseModel):
    text: str  # "" when nothing was said (silence, noise)
    seconds: float


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=600)


class LiveVoiceSummary(BaseModel):
    id: str  # Gemini's name for it
    style: str  # how it sounds
    jarvis: bool = False  # the voice Eric's Jarvis talks with
