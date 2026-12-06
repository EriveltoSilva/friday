import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict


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
