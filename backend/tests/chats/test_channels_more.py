"""The channels in front (Telegram, WhatsApp, Slack, Discord, the generic webhook), tuned:
Slack's signed events, Discord's signed interactions, voice notes written down, each
channel's own format, retries handled once, and the webhook's answer in the response."""

import hashlib
import hmac
import json
import time

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.chats.channels import adapters, audio, format, services
from src.core.database import get_sessionmaker
from src.jobs.models import Notification
from tests.chats.test_channels import Out, telegram_on, tg, tg_send
from tests.conftest import signup


def slack_on(settings):
    settings.slack_bot_token, settings.slack_signing_secret = "xoxb-1", "sign"


def slack_signed(body: dict, secret="sign", ts=None):
    raw = json.dumps(body).encode()
    ts = str(ts or int(time.time()))
    sig = "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + raw, hashlib.sha256).hexdigest()
    return raw, {"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sig}


def slack_event(text, n, **event):
    return {
        "type": "event_callback", "team_id": "T1", "event_id": f"Ev{n}",
        "event": {"type": "message", "channel_type": "im", "channel": "D1", "user": "U7",
                  "text": text, "ts": f"17.{n}", **event},
    }  # fmt: skip


async def test_slack(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    slack_on(settings)
    raw, head = slack_signed({"type": "url_verification", "challenge": "abc"})
    assert (await client.post("/channels/slack/events", content=raw, headers=head)).json() == {
        "challenge": "abc"
    }
    raw, head = slack_signed({"type": "url_verification"}, secret="wrong")
    assert (
        await client.post("/channels/slack/events", content=raw, headers=head)
    ).status_code == 401
    raw, head = slack_signed({"type": "url_verification"}, ts=int(time.time()) - 900)
    assert (
        await client.post("/channels/slack/events", content=raw, headers=head)
    ).status_code == 401

    auth = await signup(client)
    code = (await client.post("/channels/slack/pair", headers=auth)).json()["code"]
    raw, head = slack_signed(slack_event(f"<@UBAIO> {code}", 1))
    await client.post("/channels/slack/events", content=raw, headers=head)
    await client.post("/channels/slack/events", content=raw, headers=head)  # a retry
    assert len(out.sent) == 1 and out.texts()[0].startswith("Ligado")
    raw, head = slack_signed(slack_event("Bom dia", 2))
    await client.post("/channels/slack/events", content=raw, headers=head)
    assert out.sent[-1][1] == {"channel": "D1", "text": "Olá, *Ana*.", "unfurl_links": False}
    raw, head = slack_signed(slack_event("<@UBAIO> e tu?", 3, type="app_mention", channel="C9"))
    await client.post("/channels/slack/events", content=raw, headers=head)
    assert out.sent[-1][1]["thread_ts"] == "17.3" and out.sent[-1][1]["channel"] == "C9"
    n = len(out.sent)
    for ev in (slack_event("eu", 4, bot_id="B1"), slack_event("x", 5, subtype="message_changed")):
        raw, head = slack_signed(ev)
        await client.post("/channels/slack/events", content=raw, headers=head)
    assert len(out.sent) == n  # bots and edits ignored

    async with get_sessionmaker()() as db:
        from sqlalchemy import select

        from src.chats.channels.models import ChannelIdentity

        ident = await db.scalar(select(ChannelIdentity))
        assert ident.address == "T1:U7" and ident.ref == {}  # notices: a direct conversation
        db.add(Notification(user_id=ident.user_id, title="Resumo", body="ok", kind="brief"))
        await db.commit()
    await client.patch("/me/settings", headers=auth,
                       json={"brief": {"quiet_from": "00:00", "quiet_to": "00:00"}})  # fmt: skip
    assert await services.deliver(settings) == 1  # by a new direct conversation
    assert out.other[-1][0] == "/api/conversations.open"


def discord_on(settings, monkeypatch):
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    settings.discord_app_id, settings.discord_public_key = "app1", public.hex()
    settings.discord_bot_token = "BOT"
    return key


def discord_signed(key, body: dict):
    raw, ts = json.dumps(body).encode(), str(int(time.time()))
    return raw, {"X-Signature-Ed25519": key.sign(ts.encode() + raw).hex(),
                 "X-Signature-Timestamp": ts}  # fmt: skip


def baio(text, token="itok"):
    options = [{"name": "texto", "value": text}]
    user = {"id": "D42", "global_name": "Ana"}
    return {"type": 2, "token": token, "data": {"name": "baio", "options": options}, "user": user}


async def test_discord(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    key = discord_on(settings, monkeypatch)
    raw, head = discord_signed(key, {"type": 1})
    assert (
        await client.post("/channels/discord/interactions", content=raw, headers=head)
    ).json() == {"type": 1}
    other = Ed25519PrivateKey.generate()
    raw, head = discord_signed(other, {"type": 1})
    r = await client.post("/channels/discord/interactions", content=raw, headers=head)
    assert r.status_code == 401
    auth = await signup(client)
    code = (await client.post("/channels/discord/pair", headers=auth)).json()["code"]
    raw, head = discord_signed(key, baio(code))
    r = await client.post("/channels/discord/interactions", content=raw, headers=head)
    assert r.json() == {"type": 5}  # deferred, then the answer edits it
    host, sent = out.sent[-1]
    assert host == "discord.com" and sent["content"].startswith("Ligado")
    raw, head = discord_signed(key, baio("Bom dia", "t2"))
    await client.post("/channels/discord/interactions", content=raw, headers=head)
    assert out.sent[-1][1] == {"content": "Olá, **Ana**."}  # Markdown as it is
    raw, head = discord_signed(key, {"type": 2, "data": {"name": "outro"}})
    r = await client.post("/channels/discord/interactions", content=raw, headers=head)
    assert r.json()["type"] == 4
    assert await adapters.register_discord(settings)
    await services.tick(settings)  # registers once per process
    assert settings.discord_app_id in services._registered


async def test_voice_notes(settings, client, agent, monkeypatch):
    def serve(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"result": {"file_path": "voice/1.oga"}})
        if "/file/bot" in request.url.path:
            return httpx.Response(200, content=b"OGG", headers={"content-type": "audio/ogg"})
        if request.url.path == "/v21.0/MEDIA1":
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/m1"})
        if request.url.host == "lookaside.fbsbx.com":
            return httpx.Response(200, content=b"OPUS")
        sent.append((request.url.path, json.loads(request.content or b"{}")))
        return httpx.Response(200, json={"ok": True})

    sent: list = []
    monkeypatch.setattr(adapters, "transport", httpx.MockTransport(serve))
    heard: list = []

    async def transcribe(settings, data, mime):
        heard.append((data, mime))
        return "" if data == b"SILENCE" else "quero o resumo"

    monkeypatch.setattr(audio, "transcribe", transcribe)
    telegram_on(settings)
    auth = await signup(client)
    code = (await client.post("/channels/telegram/pair", headers=auth)).json()["code"]
    await tg_send(client, code)
    note = tg("") | {"update_id": 999_001}
    note["message"]["voice"] = {"file_id": "F1", "mime_type": "audio/ogg"}
    del note["message"]["text"]
    await client.post("/channels/telegram/webhook", json=note,
                      headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"})  # fmt: skip
    assert heard == [(b"OGG", "audio/ogg")]
    assert agent["stream"][-1]["history"][-1]["text"] == "quero o resumo"
    assert any(p.endswith("/sendChatAction") for p, _ in sent)  # "a escrever…"

    async def deaf(settings, data, mime):
        raise audio.NoEars()

    monkeypatch.setattr(audio, "transcribe", deaf)
    note["update_id"] = 999_002
    await client.post("/channels/telegram/webhook", json=note,
                      headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"})  # fmt: skip
    assert "escreve-me" in sent[-1][1]["text"]

    monkeypatch.setattr(audio, "transcribe", transcribe)
    settings.whatsapp_token, settings.whatsapp_phone_id = "WT", "555"
    settings.whatsapp_app_secret = "app"
    code = (await client.post("/channels/whatsapp/pair", headers=auth)).json()["code"]

    def wa(msg):
        body = {"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}
        raw = json.dumps(body).encode()
        sig = "sha256=" + hmac.new(b"app", raw, hashlib.sha256).hexdigest()
        return raw, {"X-Hub-Signature-256": sig}

    raw, head = wa({"from": "2449", "id": "w1", "type": "text", "text": {"body": code}})
    await client.post("/channels/whatsapp/webhook", content=raw, headers=head)
    raw, head = wa({"from": "2449", "id": "w2", "type": "audio", "audio": {"id": "MEDIA1"}})
    await client.post("/channels/whatsapp/webhook", content=raw, headers=head)
    assert heard[-1] == (b"OPUS", "audio/ogg")
    assert {"messaging_product": "whatsapp", "status": "read", "message_id": "w2"} in [
        b for _, b in sent
    ]
    assert sent[-1][1]["text"]["body"] == "Olá, *Ana*."  # WhatsApp's marks


async def test_telegram_html_falls_back_to_plain(settings, monkeypatch):
    seen = []

    def serve(request):
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(400 if "parse_mode" in body else 200, json={})

    monkeypatch.setattr(adapters, "transport", httpx.MockTransport(serve))
    telegram_on(settings)
    await adapters.send(settings, "telegram", "1", {}, "Olá **Ana** & <co>")
    assert seen[0]["text"] == "Olá <b>Ana</b> &amp; &lt;co&gt;"
    assert seen[1] == {"chat_id": "1", "text": "Olá Ana & <co>"}


async def test_webhook_waits_and_signs(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    signatures = []
    real = out.handler

    def handler(request):
        signatures.append(request.headers.get("X-BAIO-Signature", ""))
        return real(request)

    monkeypatch.setattr(adapters, "transport", httpx.MockTransport(handler))

    async def public(host, port=443):
        return True

    monkeypatch.setattr(adapters, "public_host", public)
    auth = await signup(client)
    r = await client.post("/channels/webhook", headers=auth, json={"label": "Mattermost"})
    secret = r.json()["inbound"].rsplit("/", 1)[1]
    r = await client.post(f"/channels/webhook/{secret}?wait=1", json={"message": "Olá"})
    assert r.json() == {"text": "Olá, Ana."}
    assert (await client.post(f"/channels/webhook/{secret}?wait=1", json={})).json() == {"text": ""}
    assert (await client.post("/channels/webhook/x?wait=1", json={"text": "a"})).status_code == 401
    assert (await client.post(f"/channels/webhook/{secret}", content=b"[1]")).status_code == 200

    r = await client.post("/channels/webhook", headers=auth,
                          json={"url": "https://n8n.example/hook"})  # fmt: skip
    secret = r.json()["inbound"].rsplit("/", 1)[1]
    await client.post(f"/channels/webhook/{secret}", json={"content": "Olá"})
    raw = json.dumps({"text": "Olá, Ana."}).encode()
    key = hashlib.sha256(secret.encode()).hexdigest()
    assert signatures[-1] == "sha256=" + hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()


def test_formats():
    md = "# Título\nOlá **Ana**, vê *isto* e [o site](https://x.ao).\n- um\n`c` <b>"
    assert format.render("whatsapp", md) == (
        "*Título*\nOlá *Ana*, vê _isto_ e o site (https://x.ao).\n• um\n`c` <b>"
    )
    assert "<https://x.ao|o site>" in format.render("slack", md)
    tele = format.render("telegram", md + "\n```\nx < y\n```")
    assert '<a href="https://x.ao">o site</a>' in tele and "<pre>x &lt; y</pre>" in tele
    assert format.render("discord", md) == md
    assert format.render("email", md).startswith(
        "Título\nOlá Ana, vê isto e o site (https://x.ao)."
    )


async def test_audio_fetch_and_the_ways_to_hear(settings, monkeypatch):
    def serve(request):
        if request.url.host == "files.slack.com":
            assert request.headers["Authorization"] == "Bearer xoxb-1"
            return httpx.Response(200, content=b"M4A", headers={"content-type": "audio/mp4"})
        if request.url.host == "cdn.discordapp.com":
            return httpx.Response(200, content=b"")
        return httpx.Response(404)

    monkeypatch.setattr(adapters, "transport", httpx.MockTransport(serve))
    slack_on(settings)
    data, mime = await audio.fetch(settings, "slack", {"url": "https://files.slack.com/a.m4a"})
    assert (data, mime) == (b"M4A", "audio/mp4")
    try:
        await audio.fetch(settings, "discord", {"url": "https://cdn.discordapp.com/x.ogg"})
        raise AssertionError
    except adapters.ChannelError as e:
        assert "buscar" in str(e)

    from src.agents.providers import gemini
    from src.voice import local

    async def by_gemini(settings, data, mime):
        return f"gemini:{mime}"

    async def by_whisper(settings, data):
        return "whisper"

    monkeypatch.setattr(gemini, "transcribe", by_gemini)
    monkeypatch.setattr(local, "transcribe_note", by_whisper)
    settings.gemini_api_key = "k"
    assert await audio.transcribe(settings, b"x", "audio/ogg; codecs=opus") == "gemini:audio/ogg"
    settings.gemini_api_key = None
    assert await audio.transcribe(settings, b"x", "audio/ogg") == "whisper"

    async def missing(settings, data):
        raise ImportError("faster_whisper")

    monkeypatch.setattr(local, "transcribe_note", missing)
    try:
        await audio.transcribe(settings, b"x", "audio/ogg")
        raise AssertionError
    except audio.NoEars:
        pass
