import datetime as dt
import uuid

from pydantic import BaseModel


class CreateWebTokenRequest(BaseModel):
    chat_id: uuid.UUID | None = None  # the conversation the voice continues


class VoiceTokenResponse(BaseModel):
    token: str
    model: str
    expires: dt.datetime
