"""Talking to the BAIO outside the app: pairing with a code, the same answers in a
conversation of the app, a written yes with a single-use code (irreversible ones only in
the app), each channel's own checks (Telegram's secret, WhatsApp's signature, Teams'
token, email's DKIM), the notices sent out, and the generic webhook."""

import datetime as dt
import hashlib
import hmac
import json
import time
import uuid

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from src.agents.enums import Risk
from src.agents.policy import Verdict
from src.agents.tools import TOOLS, Tool
from src.chats.channels import adapters, inbound, services
from src.chats.channels.models import ChannelIdentity
from src.chats.models import Message
from src.core.database import get_sessionmaker
from src.jobs.models import Notification
from tests.conftest import signup


class Out:
    """The channels' APIs, faked: what the BAIO sent, by host."""

    def __init__(self, monkeypatch):
        self.sent: list[tuple[str, dict]] = []
        self.other: list[tuple[str, dict]] = []
        monkeypatch.setattr(adapters, "transport", httpx.MockTransport(self.handler))
        adapters._teams_token.clear()

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "BOT", "expires_in": 3600})
        body = json.loads(request.content) if request.content else {}
        if "text" in body or "content" in body:  # not "a escrever…" nor read receipts
            self.sent.append((request.url.host, body))
        else:
            self.other.append((request.url.path, body))
        return httpx.Response(200, json={"ok": True})

    def texts(self) -> list[str]:
        out = []
        for _, b in self.sent:
            text = b.get("text", b.get("content"))
            out.append(text["body"] if isinstance(text, dict) else text)
        return out


def telegram_on(settings):
    settings.telegram_bot_token, settings.telegram_secret = "123:abc", "s3cret"
    settings.telegram_bot_name = "@baio_bot"


_updates = iter(range(1, 10**6))


def tg(text, chat=77):
    return {
        "update_id": next(_updates),
        "message": {
            "text": text, "chat": {"id": chat, "type": "private"},
            "from": {"username": "ana"},
        }
    }  # fmt: skip


async def tg_send(client, text, secret="s3cret", chat=77):
    return await client.post(
        "/channels/telegram/webhook", json=tg(text, chat),
        headers={"X-Telegram-Bot-Api-Secret-Token": secret},
    )  # fmt: skip


async def test_pair_then_talk_on_telegram(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    auth = await signup(client)
    listed = (await client.get("/channels", headers=auth)).json()
    assert {c["name"]: c["available"] for c in listed["channels"]}["telegram"] is False
    r = await client.post("/channels/telegram/pair", headers=auth)
    assert r.status_code == 400
    telegram_on(settings)
    r = await client.post("/channels/telegram/pair", headers=auth)
    code = r.json()["code"]
    assert len(code) == 6 and "@baio_bot" in r.json()["how"]

    assert (await tg_send(client, "olá", secret="errado")).status_code == 401
    await tg_send(client, "olá")
    assert "Ainda não te conheço" in out.texts()[-1]
    await tg_send(client, f"o meu código é {code}")
    assert out.texts()[-1].startswith("Ligado")
    await tg_send(client, "Bom dia")  # the app's own answer, in the channel's conversation
    assert out.texts()[-1] == "Olá, <b>Ana</b>."  # Telegram's HTML
    assert out.sent[-1][1]["parse_mode"] == "HTML"
    ident = (await client.get("/channels", headers=auth)).json()["identities"][0]
    assert ident["label"] == "@ana" and ident["channel"] == "telegram"
    msgs = (await client.get(f"/chats/{ident['chat_id']}/messages", headers=auth)).json()
    assert [m["content"] for m in msgs] == ["Bom dia", "Olá, **Ana**."]

    await client.patch(f"/channels/identities/{ident['id']}", headers=auth, json={"enabled": False})
    n = len(out.sent)
    await tg_send(client, "ainda aqui?")
    assert len(out.sent) == n  # off: not answered
    r = await client.delete(f"/channels/identities/{ident['id']}", headers=auth)
    assert r.status_code == 204
    await tg_send(client, "e agora?")
    assert "Ainda não te conheço" in out.texts()[-1]
    group = tg("olá") | {"message": {"text": "x", "chat": {"id": 1, "type": "group"}}}
    r = await client.post(
        "/channels/telegram/webhook", json=group,
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )  # fmt: skip
    assert r.status_code == 200 and len(out.sent) == n + 1  # groups ignored


async def paired(settings, client, auth, chat=77):
    code = (await client.post("/channels/telegram/pair", headers=auth)).json()["code"]
    await tg_send(client, code, chat=chat)


async def test_a_written_yes_with_a_code(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    telegram_on(settings)
    done = []

    async def send_it(ctx, args):
        done.append(args)
        return {"ok": True}

    monkeypatch.setitem(TOOLS, "send_note", Tool(
        name="send_note", description="envia", parameters={"type": "object", "properties": {}},
        risk=Risk.WRITE, run=send_it, label=lambda a: "Enviar a nota",
        policy=lambda a: Verdict("ask", "envia"),
    ))  # fmt: skip
    auth = await signup(client)
    await paired(settings, client, auth)
    agent["script"] = [
        {"text": ["Vou enviar."], "tool_calls": [{"id": "c1", "name": "send_note", "args": {}}]},
        {"text": ["Enviada."]},
    ]
    await tg_send(client, "envia a nota")
    said = out.texts()[-1]
    assert said.startswith("Vou enviar.") and "responde «sim " in said
    code = said.split("«sim ")[1][:4]
    wrong = "0000" if code != "0000" else "1111"
    await tg_send(client, f"sim {wrong}")
    assert "não é o da ação" in out.texts()[-1] and not done
    await tg_send(client, f"sim {code}")
    assert done == [{}] and out.texts()[-1] == "Enviada."

    agent["script"] = [
        {"text": ["Vou."], "tool_calls": [{"id": "c2", "name": "send_note", "args": {}}]},
        {"text": ["Não enviei."]},
    ]
    await tg_send(client, "envia outra")
    await tg_send(client, "não")
    assert done == [{}] and out.texts()[-1] == "Não enviei."


async def test_irreversible_only_in_the_app(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    telegram_on(settings)
    auth = await signup(client)
    await client.post("/me/memories", headers=auth, json={"content": "Gosta de café"})
    await paired(settings, client, auth)
    agent["script"] = [
        {
            "text": ["Certo."],
            "tool_calls": [{"id": "f", "name": "forget", "args": {"fact": "café"}}],
        },
    ]
    await tg_send(client, "esquece o café")
    assert "na app" in out.texts()[-1] and "sim" not in out.texts()[-1].split("na app")[1]


def signed(secret: str, body: dict) -> tuple[bytes, str]:
    raw = json.dumps(body).encode()
    return raw, "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


async def test_whatsapp(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    settings.whatsapp_token, settings.whatsapp_phone_id = "WT", "555"
    settings.whatsapp_app_secret, settings.whatsapp_verify_token = "app", "verify"
    r = await client.get("/channels/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "verify", "hub.challenge": "42"})  # fmt: skip
    assert r.text == "42"
    r = await client.get("/channels/whatsapp/webhook", params={"hub.verify_token": "x"})
    assert r.status_code == 403
    auth = await signup(client)
    code = (await client.post("/channels/whatsapp/pair", headers=auth)).json()["code"]
    body = {"entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": "244900", "profile": {"name": "Ana"}}],
        "messages": [{"from": "244900", "type": "text", "text": {"body": code}},
                     {"from": "244900", "type": "image"}],
    }}]}]}  # fmt: skip
    raw, sig = signed("app", body)
    r = await client.post(
        "/channels/whatsapp/webhook", content=raw, headers={"X-Hub-Signature-256": "sha256=0"}
    )
    assert r.status_code == 401
    await client.post(
        "/channels/whatsapp/webhook", content=raw, headers={"X-Hub-Signature-256": sig}
    )
    host, sent = out.sent[-1]
    assert host == "graph.facebook.com" and sent["to"] == "244900"
    assert sent["text"]["body"].startswith("Ligado")
    ident = (await client.get("/channels", headers=auth)).json()["identities"][0]
    assert ident["label"] == "Ana"


async def test_teams_token_checked(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    settings.teams_app_id, settings.teams_app_password = "bot-id", "bot-secret"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(inbound, "KEY", lambda token: key.public_key())
    service = "https://smba.trafficmanager.net/emea/"

    def token(**kw):
        claims = {"iss": inbound.BOT_ISSUER, "aud": "bot-id", "exp": int(time.time()) + 600,
                  "serviceurl": service, **kw}  # fmt: skip
        return "Bearer " + jwt.encode(claims, key, algorithm="RS256")

    def activity(text):
        return {"type": "message", "text": f"<at>BAIO</at> {text}", "serviceUrl": service,
                "from": {"id": "29:1", "aadObjectId": "aad-ana", "name": "Ana Silva"},
                "conversation": {"id": "a:conv"}}  # fmt: skip

    auth = await signup(client)
    code = (await client.post("/channels/teams/pair", headers=auth)).json()["code"]
    for bad in (token(aud="other"), token(serviceurl="https://evil.example/"), "Bearer x"):
        r = await client.post("/channels/teams/messages", json=activity(code),
                              headers={"Authorization": bad})  # fmt: skip
        assert r.status_code == 401
    await client.post(
        "/channels/teams/messages", json=activity(code), headers={"Authorization": token()}
    )
    host, sent = out.sent[-1]
    assert host == "smba.trafficmanager.net" and sent["text"].startswith("Ligado")
    r = await client.post(
        "/channels/teams/messages", json={"type": "conversationUpdate", "serviceUrl": service},
        headers={"Authorization": token()},
    )  # fmt: skip
    assert r.status_code == 200


class FakeMailbox:
    """The BAIO's mailbox: one authentic email, one not."""

    def __init__(self, host, port, timeout=None):
        self.stored = []

    def login(self, user, password):
        pass

    def select(self, box):
        return "OK", [b"2"]

    def search(self, charset, what):
        return "OK", [b"1 2"]

    def fetch(self, num, what):
        auth = b"Authentication-Results: mx; dkim=pass\r\n" if num == b"1" else b""
        raw = (auth + b"From: Ana <Ana@Empresa.ao>\r\nSubject: " + FakeMailbox.subject.encode()
               + b"\r\n\r\nOla BAIO\r\n\r\nEm 5/12 escreveu:\r\n> antigo\r\n")  # fmt: skip
        return "OK", [(b"1 (RFC822 {1}", raw), b")"]

    def store(self, num, flags, value):
        pass

    def logout(self):
        pass


async def test_email_channel(settings, client, agent, monkeypatch):
    sent = []
    monkeypatch.setattr(
        adapters, "SMTP", lambda cfg, to, subject, text: sent.append((to, subject, text))
    )
    monkeypatch.setattr(inbound, "IMAP", FakeMailbox)
    settings.channel_email = {"address": "baio@b.ao", "imap_host": "imap.b.ao",
                              "smtp_host": "smtp.b.ao", "password": "x"}  # fmt: skip
    auth = await signup(client)
    code = (await client.post("/channels/email/pair", headers=auth)).json()["code"]
    FakeMailbox.subject = f"Codigo {code}"
    await services.tick(settings)
    assert len(sent) == 1  # only the authentic one was read
    assert sent[0][0] == "ana@empresa.ao" and sent[0][1] == f"Re: Codigo {code}"
    assert sent[0][2].startswith("Ligado")
    FakeMailbox.subject = "Pergunta"
    await services.tick(settings)
    assert sent[-1][2] == "Olá, Ana."  # plain text by email
    question = agent["stream"][-1]["history"][-1]["text"]
    assert "Ola BAIO" in question and "antigo" not in question


async def test_notices_go_out_outside_quiet_hours(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)
    telegram_on(settings)
    auth = await signup(client)
    await paired(settings, client, auth)
    n = len(out.sent)
    async with get_sessionmaker()() as db:
        ident = await db.scalar(select(ChannelIdentity))
        db.add(Notification(user_id=ident.user_id, title="Resumo do dia", body="3 reuniões",
                            kind="brief"))  # fmt: skip
        db.add(Notification(user_id=ident.user_id, title="Outra coisa", kind="misc"))
        await db.commit()
    # all day quiet: kept in the app's list only
    await client.patch("/me/settings", headers=auth,
                       json={"brief": {"quiet_from": "00:00", "quiet_to": "23:59"}})  # fmt: skip
    assert await services.deliver(settings) == 0
    async with get_sessionmaker()() as db:
        ident = await db.scalar(select(ChannelIdentity))
        db.add(Notification(user_id=ident.user_id, title="Lembrete", body="ligar ao Rui",
                            kind="reminder", created_at=dt.datetime.now(dt.UTC)))  # fmt: skip
        await db.commit()
    await client.patch("/me/settings", headers=auth, json={"brief": {"alerts": True,
                       "quiet_from": "00:00", "quiet_to": "00:00"}})  # fmt: skip
    assert await services.deliver(settings) == 1
    assert out.texts()[n:] == ["Lembrete\nligar ao Rui"]
    assert await services.deliver(settings) == 0  # each once


async def test_generic_webhook(settings, client, agent, monkeypatch):
    out = Out(monkeypatch)

    async def public(host, port=443):
        return host == "hooks.example.com"

    monkeypatch.setattr(adapters, "public_host", public)
    auth = await signup(client)
    r = await client.post("/channels/webhook", headers=auth, json={"url": "http://x"})
    assert r.status_code == 400
    r = await client.post(
        "/channels/webhook",
        headers=auth,
        json={"url": "https://hooks.example.com/in", "label": "n8n"},
    )
    inbound_url = r.json()["inbound"]
    secret = inbound_url.rsplit("/", 1)[1]
    assert (await client.post("/channels/webhook/nope", json={"text": "x"})).status_code == 401
    await client.post(f"/channels/webhook/{secret}", json={"text": "Olá"})
    assert out.sent[-1] == ("hooks.example.com", {"text": "Olá, Ana."})
    async with get_sessionmaker()() as db:
        chat_id = (await db.scalar(select(ChannelIdentity))).chat_id
        count = len((await db.scalars(select(Message).where(Message.chat_id == chat_id))).all())
    assert count == 2


def test_pieces():
    assert adapters.pieces("a\nb", 10) == ["a\nb"]
    assert adapters.pieces("x" * 25, 10) == ["x" * 10, "x" * 10, "x" * 5]
    assert adapters.pieces("aaaa\nbbbb\ncccc", 9) == ["aaaa\nbbbb", "cccc"]
    assert uuid.UUID(int=0)  # (the module imports stay used)
