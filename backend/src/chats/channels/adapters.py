"""Sending to each channel (OpenJarvis' channels/*.py `send`, done here with the right
credentials: Teams with a Bot Framework token, not the app's password), each in its own
format (format.py) and in pieces it accepts.

    send(settings, channel, address, ref, text)   -> None (ChannelError)
    working(settings, channel, incoming)          "a escrever…" / read receipt, while it thinks
    available(settings, name) / how(settings, name)

`transport` is swapped for a fake in tests.
"""

import asyncio
import hashlib
import hmac
import html
import json
import re
import smtplib
import time
from email.message import EmailMessage
from urllib.parse import urlsplit

import httpx

from src.chats.channels import format as fmt
from src.chats.channels import others
from src.core.addresses import public_host
from src.core.config import Settings

TIMEOUT = 15.0
transport: httpx.AsyncBaseTransport | None = None
_teams_token: dict = {}  # {"token", "until"}: a Bot Framework token is good for an hour
LIMIT = {"telegram": 4000, "whatsapp": 4000, "slack": 3500, "discord": 1900, "teams": 20_000,
         "email": 100_000, "webhook": 10_000, **others.LIMIT}  # fmt: skip
DISCORD = "https://discord.com/api/v10"


class ChannelError(Exception):
    pass


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT, transport=transport)


def available(settings: Settings, name: str) -> bool:
    if name in others.CHANNELS:
        return others.available(settings, name)
    return {
        "telegram": bool(settings.telegram_bot_token and settings.telegram_secret),
        "whatsapp": bool(settings.whatsapp_token and settings.whatsapp_phone_id),
        "slack": bool(settings.slack_bot_token and settings.slack_signing_secret),
        "discord": bool(settings.discord_app_id and settings.discord_public_key),
        "teams": bool(settings.teams_app_id and settings.teams_app_password),
        "email": bool(settings.channel_email.get("address")),
        "webhook": True,
    }.get(name, False)


def how(settings: Settings, name: str, code: str = "") -> str:
    if name in others.CHANNELS:
        return others.how(settings, name)
    bot = (settings.telegram_bot_name or "").lstrip("@")
    link = f" Ou abre https://t.me/{bot}?start={code}" if bot and code else ""
    return {
        "telegram": f"Envia o código ao bot @{bot or 'do BAIO'} no Telegram.{link}",
        "whatsapp": "Envia o código por WhatsApp para "
        f"{settings.whatsapp_number or 'o número do BAIO'}.",
        "slack": "Escreve o código numa mensagem direta à app BAIO no Slack.",
        "discord": "No Discord, usa o comando /baio com o código (numa mensagem direta à app "
        "ou num servidor onde ela esteja).",
        "teams": "Abre o BAIO no Teams e escreve-lhe o código.",
        "email": f"Envia um email a {settings.channel_email.get('address', '')} "
        "com o código no assunto.",
        "webhook": "Cria um webhook com o endereço para onde o BAIO responde.",
    }[name]


def pieces(text: str, limit: int) -> list[str]:
    """Cut by paragraphs (then by lines) so each piece fits."""
    out, cur = [], ""
    for part in text.split("\n"):
        while len(part) > limit:
            out.append(part[:limit])
            part = part[limit:]
        if len(cur) + len(part) + 1 > limit:
            out.append(cur)
            cur = part
        else:
            cur = f"{cur}\n{part}" if cur else part
    if cur.strip():
        out.append(cur)
    return out or [""]


async def _post(url: str, method: str = "POST", **kw) -> httpx.Response:
    async with client() as c:
        r = await c.request(method, url, **kw)
    if r.status_code >= 300:
        raise ChannelError(f"{urlsplit(url).hostname} respondeu {r.status_code}: {r.text[:200]}")
    return r


async def teams_token(settings: Settings) -> str:
    if _teams_token.get("until", 0) > time.time() + 60:
        return _teams_token["token"]
    url = f"https://login.microsoftonline.com/{settings.teams_tenant}/oauth2/v2.0/token"
    r = await _post(url, data={
        "grant_type": "client_credentials", "client_id": settings.teams_app_id,
        "client_secret": settings.teams_app_password,
        "scope": "https://api.botframework.com/.default",
    })  # fmt: skip
    body = r.json()
    _teams_token.update(
        token=body["access_token"], until=time.time() + body.get("expires_in", 3600)
    )
    return body["access_token"]


def _smtp_send(cfg: dict, to: str, subject: str, text: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["address"], to, subject
    msg.set_content(text)
    with smtplib.SMTP(cfg["smtp_host"], int(cfg.get("smtp_port", 587)), timeout=30) as s:
        s.starttls()
        s.login(cfg.get("user") or cfg["address"], cfg["password"])
        s.send_message(msg)


SMTP = _smtp_send  # tests: a fake


async def _telegram(settings: Settings, chat: str, piece: str) -> None:
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    try:
        await _post(url, json={"chat_id": chat, "text": piece, "parse_mode": "HTML",
                               "link_preview_options": {"is_disabled": True}})  # fmt: skip
    except ChannelError as e:  # Telegram refused the HTML: the same, as plain text
        if "400" not in str(e):
            raise
        plain = html.unescape(re.sub(r"<[^>]+>", "", piece))
        await _post(url, json={"chat_id": chat, "text": plain})


async def _slack(settings: Settings, address: str, ref: dict, piece: str) -> None:
    head = {"Authorization": f"Bearer {settings.slack_bot_token}"}
    channel = ref.get("channel")
    if not channel:  # a notice: the direct conversation with the user
        opened = (await _post("https://slack.com/api/conversations.open", headers=head,
                              json={"users": address.split(":")[-1]})).json()  # fmt: skip
        channel = (opened.get("channel") or {}).get("id")
    body = {"channel": channel, "text": piece, "unfurl_links": False}
    if ref.get("thread"):
        body["thread_ts"] = ref["thread"]
    answer = (await _post("https://slack.com/api/chat.postMessage", headers=head, json=body)).json()
    if not answer.get("ok"):
        raise ChannelError(f"o Slack respondeu: {answer.get('error', '?')}")


async def _discord(settings: Settings, address: str, ref: dict, piece: str, first: bool) -> None:
    if ref.get("interaction"):  # the answer to a /baio: the deferred reply, then follow-ups
        base = f"{DISCORD}/webhooks/{settings.discord_app_id}/{ref['interaction']}"
        if first:
            await _post(f"{base}/messages/@original", "PATCH", json={"content": piece})
        else:
            await _post(base, json={"content": piece})
        return
    head = {"Authorization": f"Bot {settings.discord_bot_token}"}
    dm = (await _post(f"{DISCORD}/users/@me/channels", headers=head,
                      json={"recipient_id": address})).json()  # fmt: skip
    await _post(f"{DISCORD}/channels/{dm['id']}/messages", headers=head, json={"content": piece})


async def _webhook(key: str, ref: dict, piece: str) -> None:
    url = ref.get("url", "")
    host = urlsplit(url).hostname or ""
    if not url.startswith("https://") or await public_host(host) is not True:
        raise ChannelError("o webhook tem de ser um endereço https público")
    raw = json.dumps({"text": piece}).encode()
    # signed with the webhook's key (the sha256 of its secret): the other side can check it
    signature = hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()
    await _post(url, content=raw, headers={"Content-Type": "application/json",
                                           "X-BAIO-Signature": f"sha256={signature}"})  # fmt: skip


async def send(settings: Settings, channel: str, address: str, ref: dict, text: str) -> None:
    text = fmt.render(channel, text)
    if channel not in LIMIT:
        raise ChannelError(f"canal desconhecido: {channel}")
    parts = [text] if channel == "email" else pieces(text, LIMIT[channel])
    for i, piece in enumerate(parts):
        if channel == "telegram":
            await _telegram(settings, address, piece)
        elif channel == "whatsapp":
            await _post(
                f"https://graph.facebook.com/v21.0/{settings.whatsapp_phone_id}/messages",
                headers={"Authorization": f"Bearer {settings.whatsapp_token}"},
                json={"messaging_product": "whatsapp", "to": address, "type": "text",
                      "text": {"body": piece, "preview_url": False}},
            )  # fmt: skip
        elif channel == "slack":
            await _slack(settings, address, ref, piece)
        elif channel == "discord":
            await _discord(settings, address, ref, piece, first=i == 0)
        elif channel == "teams":
            base = ref.get("service_url", "").rstrip("/")
            if not base.startswith("https://"):
                raise ChannelError("falta o endereço do Teams desta conversa")
            await _post(
                f"{base}/v3/conversations/{ref.get('conversation', '')}/activities",
                headers={"Authorization": f"Bearer {await teams_token(settings)}"},
                json={"type": "message", "text": piece},
            )
        elif channel == "email":
            subject = ref.get("subject") or "BAIO"
            if not subject.lower().startswith("re:"):
                subject = f"Re: {subject}"
            await asyncio.to_thread(SMTP, settings.channel_email, address, subject, piece)
        elif channel == "webhook":
            await _webhook(address, ref, piece)
        elif channel in others.CHANNELS:
            await others.send(settings, channel, address, ref, piece)
        else:
            raise ChannelError(f"canal desconhecido: {channel}")


async def working(settings: Settings, channel: str, address: str, ref: dict) -> None:
    """While the answer is being made: Telegram says "a escrever…", WhatsApp marks the
    message read (blue ticks). Best effort: never stops the answer."""
    try:
        if channel == "telegram":
            await _post(
                f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendChatAction",
                json={"chat_id": address, "action": "typing"},
            )
        elif channel == "whatsapp" and ref.get("message"):
            await _post(
                f"https://graph.facebook.com/v21.0/{settings.whatsapp_phone_id}/messages",
                headers={"Authorization": f"Bearer {settings.whatsapp_token}"},
                json={"messaging_product": "whatsapp", "status": "read",
                      "message_id": ref["message"]},
            )  # fmt: skip
    except (ChannelError, httpx.HTTPError):
        pass


async def register_discord(settings: Settings) -> bool:
    """The /baio command (global, in servers and in direct messages): set on start."""
    if not (available(settings, "discord") and settings.discord_bot_token):
        return False
    command = {
        "name": "baio", "type": 1, "description": "Fala com o BAIO",
        "contexts": [0, 1, 2], "integration_types": [0, 1],
        "options": [{"type": 3, "name": "texto", "description": "o que queres dizer",
                     "required": True}],
    }  # fmt: skip
    await _post(
        f"{DISCORD}/applications/{settings.discord_app_id}/commands", "PUT",
        headers={"Authorization": f"Bot {settings.discord_bot_token}"}, json=[command],
    )  # fmt: skip
    return True
