import datetime as dt
import uuid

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
