import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class PairingResponse(BaseModel):
    code: str  # 6 digits, said once on the PC
    expires_at: dt.datetime


class PairDeviceRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    code: str = Field(pattern=r"^\d{6}$")
    name: str = Field(min_length=1, max_length=80)
    platform: str = Field(min_length=1, max_length=20)


class PairedResponse(BaseModel):
    device_id: uuid.UUID
    token: str  # the PC keeps it (encrypted) and connects with it; shown only now


class DeviceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    platform: str
    online: bool = False
    last_seen_at: dt.datetime | None
    created_at: dt.datetime
