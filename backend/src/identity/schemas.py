import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict

from src.identity.enums import UserRole


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: str


class UserSummary(UserResponse):
    """A user as the administrator sees them."""

    is_active: bool
    created_at: dt.datetime


class PatchUserRequest(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None
