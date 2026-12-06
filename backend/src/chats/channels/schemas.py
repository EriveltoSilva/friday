import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ChannelSummary(BaseModel):
    """One channel and whether this server offers it."""

    name: str
    title: str
    available: bool
    how: str  # where to send the code


class IdentityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    channel: str
    label: str
    chat_id: uuid.UUID | None
    enabled: bool
    notify: bool
    created_at: dt.datetime


class ChannelsResponse(BaseModel):
    channels: list[ChannelSummary]
    identities: list[IdentityResponse]


class PairingResponse(BaseModel):
    code: str
    expires_at: dt.datetime
    how: str


class PatchIdentityRequest(BaseModel):
    enabled: bool | None = None
    notify: bool | None = None


class CreateWebhookRequest(BaseModel):
    """A generic webhook: the BAIO answers by POSTing {"text"} to `url`, signed
    (X-BAIO-Signature: sha256 HMAC with the sha256 of the secret), or in the response itself
    when called with ?wait=1 (n8n, Power Automate... any bridge)."""

    url: str = Field("", max_length=500)  # "" = only answered in the response (?wait=1)
    label: str = Field("Webhook", max_length=60)


class WebhookResponse(BaseModel):
    identity: IdentityResponse
    inbound: str  # where to POST {"text"}: its secret is in the address, shown once
