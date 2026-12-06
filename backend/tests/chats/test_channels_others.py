"""The other channels: Google Chat (Google's token) and SMS by Twilio (its signature)."""

import json
import time
import urllib.parse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from src.chats.channels import adapters, format, others, services
from src.chats.channels.models import ChannelIdentity
from src.core.database import get_sessionmaker
from src.jobs.models import Notification
from tests.conftest import signup


class Api:
    """Every API the BAIO calls, faked: (method, host + path, body), and set answers."""

    def __init__(self, monkeypatch, answers: dict | None = None):
        self.calls: list[tuple[str, str, object]] = []
        self.answers = answers or {}
        monkeypatch.setattr(adapters, "transport", httpx.MockTransport(self.handler))
        others._google_cache.clear()

    def handler(self, request: httpx.Request) -> httpx.Response:
        raw = request.content.decode() if request.content else ""
        try:
            body: object = json.loads(raw) if raw else {}
        except ValueError:
            body = dict(urllib.parse.parse_qsl(raw))
        where = f"{request.url.host}{request.url.path}"
        self.calls.append((request.method, where, body))
        for part, answer in self.answers.items():
            if part in where:
                return httpx.Response(200, json=answer(request) if callable(answer) else answer)
        return httpx.Response(200, json={"ok": True})

    def to(self, part: str) -> list:
        return [b for _, w, b in self.calls if part in w]


async def pair(client, auth, name) -> str:
    return (await client.post(f"/channels/{name}/pair", headers=auth)).json()["code"]


async def identity() -> ChannelIdentity:
    async with get_sessionmaker()() as db:
        return await db.scalar(select(ChannelIdentity))


async def notice(client, auth, title="Lembrete", body="ligar ao Rui"):
    quiet = {"brief": {"quiet_from": "00:00", "quiet_to": "00:00"}}  # never quiet
    await client.patch("/me/settings", headers=auth, json=quiet)
    ident = await identity()
    async with get_sessionmaker()() as db:
        db.add(Notification(user_id=ident.user_id, title=title, body=body, kind="reminder"))
        await db.commit()


# ---------------------------------------------------------------- Google Chat


async def test_google_chat(settings, client, agent, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()  # fmt: skip
    settings.google_chat = {"project_number": "4242", "service_account": {
        "client_email": "baio@proj.iam.gserviceaccount.com", "private_key": pem}}  # fmt: skip
    monkeypatch.setattr(others, "KEY", lambda token: key.public_key())
    api = Api(monkeypatch, {"oauth2.googleapis.com": {"access_token": "SA", "expires_in": 3600}})

    def token(**kw):
        claims = {"iss": others.CHAT_ISSUER, "aud": "4242", "exp": int(time.time()) + 600, **kw}
        return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}

    def event(text, n, space="spaces/DM1", kind="DM"):
        return {"type": "MESSAGE", "space": {"name": space, "type": kind},
                "message": {"name": f"{space}/messages/{n}", "text": text,
                            "sender": {"name": "users/77", "displayName": "Ana"},
                            "thread": {"name": f"{space}/threads/{n}"}}}  # fmt: skip

    auth = await signup(client)
    code = await pair(client, auth, "google_chat")
    for bad in (token(aud="1"), token(iss="x@evil"), {"Authorization": "Bearer x"}):
        r = await client.post("/channels/google-chat/events", json=event(code, 1), headers=bad)
        assert r.status_code == 401
    r = await client.post("/channels/google-chat/events", json=event(code, 1), headers=token())
    assert r.json() == {}
    sent = api.to("chat.googleapis.com/v1/spaces/DM1/messages")
    assert sent[-1]["text"].startswith("Ligado") and "thread" not in sent[-1]
    assert (await identity()).ref == {"space": "spaces/DM1"}
    # the token is asked once; a mention in a room: answered in its thread
    room = event("@BAIO quanto é 2+2?", 2, "spaces/ROOM", "ROOM")
    room["message"]["argumentText"] = "quanto é 2+2?"
    await client.post("/channels/google-chat/events", json=room, headers=token())
    reply = api.to("spaces/ROOM/messages")[-1]
    assert reply["thread"] == {"name": "spaces/ROOM/threads/2"} and reply["text"] == "Olá, *Ana*."
    assert len(api.to("oauth2.googleapis.com")) == 1
    assert (await identity()).ref == {"space": "spaces/DM1"}  # notices stay in the DM
    # the add-on format, and an event that is not a message
    addon = {"chat": {"messagePayload": {"space": {"name": "spaces/DM1", "spaceType":
             "DIRECT_MESSAGE"}, "message": event("Olá", 3)["message"]}}}  # fmt: skip
    await client.post("/channels/google-chat/events", json=addon, headers=token())
    assert len(api.to("spaces/DM1/messages")) == 2
    added = {"type": "ADDED_TO_SPACE", "space": {"name": "spaces/DM1"}}
    await client.post("/channels/google-chat/events", json=added, headers=token())
    assert len(api.to("spaces/DM1/messages")) == 2
    await notice(client, auth)
    assert await services.deliver(settings) == 1
    assert api.to("spaces/DM1/messages")[-1]["text"] == "Lembrete\nligar ao Rui"


# ---------------------------------------------------------------- SMS


async def test_sms(settings, client, agent, monkeypatch):
    settings.sms_twilio = {"account_sid": "AC1", "auth_token": "tw", "from": "+244900000000"}
    api = Api(monkeypatch)
    url = others.sms_url(settings)
    assert url == "http://localhost:3000/api/channels/sms/webhook"

    def form(text, sid):
        return {"From": "+244923456789", "Body": text, "MessageSid": sid, "NumMedia": "0"}

    async def post(data, token="tw"):
        sig = others.twilio_signature(token, url, data)
        return await client.post("/channels/sms/webhook", data=data,
                                 headers={"X-Twilio-Signature": sig})  # fmt: skip

    auth = await signup(client)
    code = await pair(client, auth, "sms")
    assert (await post(form(code, "SM1"), token="other")).status_code == 401
    r = await post(form(code, "SM1"))
    assert r.text == "<Response/>" and r.headers["content-type"].startswith("text/xml")
    await post(form(code, "SM1"))  # Twilio again: once
    sms = api.to("api.twilio.com/2010-04-01/Accounts/AC1/Messages.json")
    assert len(sms) == 1 and sms[0]["To"] == "+244923456789" and sms[0]["Body"].startswith("Ligado")
    await post(form("Bom dia", "SM2"))
    assert api.to("Messages.json")[-1]["Body"] == "Olá, Ana."  # plain text
    await post(form("", "SM3"))
    assert len(api.to("Messages.json")) == 2


# ---------------------------------------------------------------- the rest


def test_catalog_and_formats(settings):
    assert not adapters.available(settings, "sms")
    for gone in ("mattermost", "zulip", "matrix"):  # removed: never offered
        assert not adapters.available(settings, gone) and gone not in services.TITLES
    for name in others.CHANNELS:
        assert adapters.how(settings, name)
        assert name in services.TITLES and name in adapters.LIMIT
    assert format.render("google_chat", "**Ana** [x](https://a.ao)") == "*Ana* <https://a.ao|x>"
    assert format.render("sms", "**Ana**") == "Ana"
    assert others.notice_ref("sms", {}) == {}


async def test_unknown_channel_is_refused(settings):
    with pytest.raises(adapters.ChannelError):
        await adapters.send(settings, "pombo", "x", {}, "olá")
    with pytest.raises(adapters.ChannelError):
        await others.send(settings, "pombo", "x", {}, "olá")
    with pytest.raises(adapters.ChannelError):
        await others.send(settings, "google_chat", "x", {}, "olá")
