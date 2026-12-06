"""GET    /channels                         the channels offered, and mine
POST   /channels/{name}/pair             a code to send from that channel (10 minutes)
POST   /channels/webhook                 a generic webhook: its address, shown once
PATCH  /channels/identities/{id}         {enabled?, notify?}
DELETE /channels/identities/{id}         unlinked

The channels' own calls (no session: each is checked in inbound.py), answered at once and
handled after the response:
POST   /channels/telegram/webhook        X-Telegram-Bot-Api-Secret-Token
GET    /channels/whatsapp/webhook        Meta's verification (hub.verify_token)
POST   /channels/whatsapp/webhook        X-Hub-Signature-256
POST   /channels/slack/events            X-Slack-Signature (and the url_verification)
POST   /channels/discord/interactions    X-Signature-Ed25519 (PING, and /baio)
POST   /channels/teams/messages          Bot Framework token
POST   /channels/webhook/{secret}        {"text"}; ?wait=1: the answer in the response
POST   /channels/google-chat/events      Google's token (for this project)
POST   /channels/sms/webhook             X-Twilio-Signature (form), answered with empty TwiML
"""

import hmac
import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request
from fastapi.responses import PlainTextResponse, Response

from src.chats.channels import inbound, others
from src.chats.channels.schemas import (
    ChannelsResponse,
    CreateWebhookRequest,
    IdentityResponse,
    PairingResponse,
    PatchIdentityRequest,
    WebhookResponse,
)
from src.chats.channels.services import (
    ChannelService,
    answer_now,
    get_channel_service,
    handle,
    webhook_identity,
)
from src.core.config import SettingsDep
from src.core.exceptions import UnauthenticatedException
from src.core.security import CurrentUser

router = APIRouter(prefix="/channels", tags=["channels"])
Service = Annotated[ChannelService, Depends(get_channel_service)]


@router.get("")
async def catalog(user: CurrentUser, service: Service) -> ChannelsResponse:
    return await service.catalog(user)


@router.post("/webhook")
async def create_webhook(
    body: CreateWebhookRequest, user: CurrentUser, service: Service
) -> WebhookResponse:
    return await service.webhook(user, body)


@router.post("/{name}/pair")
async def pair(name: str, user: CurrentUser, service: Service) -> PairingResponse:
    return await service.pair(user, name)


@router.patch("/identities/{identity_id}")
async def patch(
    identity_id: uuid.UUID, body: PatchIdentityRequest, user: CurrentUser, service: Service
) -> IdentityResponse:
    return await service.patch(user, identity_id, body)


@router.delete("/identities/{identity_id}", status_code=204)
async def remove(identity_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.delete(user, identity_id)


def _refused(e: inbound.Refused) -> UnauthenticatedException:
    return UnauthenticatedException(str(e))


@router.post("/telegram/webhook", include_in_schema=False)
async def telegram(
    request: Request, tasks: BackgroundTasks, settings: SettingsDep,
    secret: Annotated[str, Header(alias="X-Telegram-Bot-Api-Secret-Token")] = "",
) -> dict:  # fmt: skip
    try:
        incoming = inbound.telegram(settings, secret, await request.json())
    except inbound.Refused as e:
        raise _refused(e) from e
    if incoming:
        tasks.add_task(handle, settings, "telegram", incoming)
    return {"ok": True}


@router.get("/whatsapp/webhook", include_in_schema=False)
async def whatsapp_verify(
    settings: SettingsDep,
    mode: Annotated[str, Query(alias="hub.mode")] = "",
    token: Annotated[str, Query(alias="hub.verify_token")] = "",
    challenge: Annotated[str, Query(alias="hub.challenge")] = "",
) -> Response:
    expected = settings.whatsapp_verify_token
    if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge)
    return Response(status_code=403)


@router.post("/whatsapp/webhook", include_in_schema=False)
async def whatsapp(
    request: Request, tasks: BackgroundTasks, settings: SettingsDep,
    signature: Annotated[str, Header(alias="X-Hub-Signature-256")] = "",
) -> dict:  # fmt: skip
    try:
        messages = inbound.whatsapp(settings, signature, await request.body())
    except inbound.Refused as e:
        raise _refused(e) from e
    for incoming in messages:
        tasks.add_task(handle, settings, "whatsapp", incoming)
    return {"ok": True}


@router.post("/slack/events", include_in_schema=False)
async def slack(
    request: Request, tasks: BackgroundTasks, settings: SettingsDep,
    timestamp: Annotated[str, Header(alias="X-Slack-Request-Timestamp")] = "",
    signature: Annotated[str, Header(alias="X-Slack-Signature")] = "",
) -> dict:  # fmt: skip
    try:
        body = inbound.slack(settings, timestamp, signature, await request.body())
    except inbound.Refused as e:
        raise _refused(e) from e
    if body.get("type") == "url_verification":
        return {"challenge": body.get("challenge", "")}
    if incoming := inbound.slack_message(body):
        tasks.add_task(handle, settings, "slack", incoming)
    return {"ok": True}


@router.post("/discord/interactions", include_in_schema=False)
async def discord(
    request: Request, tasks: BackgroundTasks, settings: SettingsDep,
    signature: Annotated[str, Header(alias="X-Signature-Ed25519")] = "",
    timestamp: Annotated[str, Header(alias="X-Signature-Timestamp")] = "",
) -> dict:  # fmt: skip
    try:
        body = inbound.discord(settings, signature, timestamp, await request.body())
    except inbound.Refused as e:
        raise _refused(e) from e
    if body.get("type") == 1:
        return {"type": 1}  # PING: Discord checking the endpoint
    if incoming := inbound.discord_command(body):
        tasks.add_task(handle, settings, "discord", incoming)
        return {"type": 5}  # "a pensar…": the answer follows (adapters._discord)
    return {"type": 4, "data": {"content": "Não conheço esse comando.", "flags": 64}}


@router.post("/teams/messages", include_in_schema=False)
async def teams(
    request: Request, tasks: BackgroundTasks, settings: SettingsDep,
    authorization: Annotated[str, Header()] = "",
) -> dict:  # fmt: skip
    try:
        incoming = inbound.teams(settings, authorization, await request.json())
    except inbound.Refused as e:
        raise _refused(e) from e
    if incoming:
        tasks.add_task(handle, settings, "teams", incoming)
    return {}


@router.post("/webhook/{secret}", include_in_schema=False)
async def generic(
    secret: str, request: Request, tasks: BackgroundTasks, settings: SettingsDep,
    wait: bool = False,
) -> dict:  # fmt: skip
    try:
        body = await request.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    # {"text"}, or what bridges send: {"message"}, {"content"}
    text = str(body.get("text") or body.get("message") or body.get("content") or "")[:20_000]
    if wait:
        answer = await answer_now(settings, secret, text)
        if answer is None:
            raise UnauthenticatedException("webhook desconhecido")
        return {"text": answer}
    incoming = await webhook_identity(secret)
    if incoming is None:
        raise UnauthenticatedException("webhook desconhecido")
    incoming.text = text
    tasks.add_task(handle, settings, "webhook", incoming)
    return {"ok": True}


@router.post("/google-chat/events", include_in_schema=False)
async def google_chat(
    request: Request, tasks: BackgroundTasks, settings: SettingsDep,
    authorization: Annotated[str, Header()] = "",
) -> dict:  # fmt: skip
    try:
        incoming = others.google_chat(settings, authorization, await request.json())
    except inbound.Refused as e:
        raise _refused(e) from e
    if incoming:
        tasks.add_task(handle, settings, "google_chat", incoming)
    return {}  # nothing now: the answer follows through the Chat API


@router.post("/sms/webhook", include_in_schema=False)
async def sms(
    request: Request, tasks: BackgroundTasks, settings: SettingsDep,
    signature: Annotated[str, Header(alias="X-Twilio-Signature")] = "",
) -> Response:  # fmt: skip
    form = {k: str(v) for k, v in (await request.form()).items()}
    try:
        incoming = others.sms(settings, signature, form)
    except inbound.Refused as e:
        raise _refused(e) from e
    if incoming:
        tasks.add_task(handle, settings, "sms", incoming)
    return Response("<Response/>", media_type="text/xml")
