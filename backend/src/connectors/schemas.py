import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class SyncResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    last_sync: dt.datetime | None
    last_error: str | None
    items: int
    paging: bool


class AccountResponse(BaseModel):
    id: uuid.UUID
    connector: str
    label: str
    enabled: bool
    last_error: str | None
    created_at: dt.datetime
    syncs: list[SyncResponse] = Field(default_factory=list)


class ConnectorSummary(BaseModel):
    """One connector of the catalog, and the user's account in it (if connected)."""

    name: str
    title: str
    group: str
    auth: str  # oauth | key | password | none | device
    sources: list[str]
    hint: str
    fields: list[str]
    sensitive: bool
    device: bool  # read on the user's PC by the desktop app, never on the server
    mac: bool = False  # only on a Mac
    available: bool  # the administrator registered its OAuth app (or none is needed)
    account: AccountResponse | None = None


class ConnectRequest(BaseModel):
    """A key-, password- or folder-based connector: the fields the page asked for; the
    secret ones are sealed and never shown again. OAuth ones only take `back`."""

    fields: dict[str, str] = Field(default_factory=dict)
    back: str = Field("/meu-agente", max_length=200)
    device: str = Field("", max_length=80)  # the desktop app connecting one read on this PC


class ConnectResponse(BaseModel):
    url: str | None = None  # OAuth: send the browser here
    account: AccountResponse | None = None


class PatchAccountRequest(BaseModel):
    enabled: bool


class PushedItem(BaseModel):
    """One thing the desktop app read on the user's PC (notes, messages, health...)."""

    ref: str = Field(max_length=300)
    title: str = Field("", max_length=500)
    body: str = Field("", max_length=20_000)
    who: str = Field("", max_length=200)
    people: list[str] = Field(default_factory=list, max_length=50)
    at: dt.datetime | None = None
    ends_at: dt.datetime | None = None
    url: str = Field("", max_length=1000)
    meta: dict = Field(default_factory=dict)
    important: bool = False
    done: bool = False


class PushRequest(BaseModel):
    """A batch from the desktop app. `keep_only`: every ref the source has now (the last
    batch of a full read): the others are gone."""

    source: str
    items: list[PushedItem] = Field(default_factory=list, max_length=500)
    keep_only: list[str] | None = Field(None, max_length=50_000)


class PushResponse(BaseModel):
    kept: int
    removed: int
