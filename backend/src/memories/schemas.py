import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field

from src.memories.enums import MemoryCategory, MemoryTrust


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    content: str
    pinned: bool
    learned: bool  # learned from a conversation (False: written by the user)
    trust: str  # MemoryTrust: untrusted facts never reach a prompt until promoted
    created_at: dt.datetime
    updated_at: dt.datetime
    last_used_at: dt.datetime | None


class CreateMemoryRequest(BaseModel):
    content: str = Field(min_length=2, max_length=500)
    category: MemoryCategory = MemoryCategory.OTHER
    pinned: bool = False


class PatchMemoryRequest(BaseModel):
    content: str | None = Field(None, min_length=2, max_length=500)
    category: MemoryCategory | None = None
    pinned: bool | None = None
    trust: MemoryTrust | None = None  # "trusted": the user reviewed it and vouches for it
