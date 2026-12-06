import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ConnectionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    url: str
    enabled: bool
    has_key: bool = False
    tools: list[dict]
    last_error: str | None
    created_at: dt.datetime


class PatchConnectionRequest(BaseModel):
    enabled: bool


class CreateConnectionRequest(BaseModel):
    """An MCP server the user adds on O meu agente: a short name, its address, its key."""

    name: str = Field(max_length=40)
    url: str = Field(max_length=500)
    key: str = Field("", max_length=4000)  # sealed, never shown again
