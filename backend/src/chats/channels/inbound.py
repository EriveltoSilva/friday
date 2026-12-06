"""What arrives from each channel, checked before anything is read: Telegram's secret
token, WhatsApp's signature (the app secret), Teams' Bot Framework token (signed by
Microsoft, for this bot), email's DKIM/SPF result. Each gives Incoming, or None when it is
not a message from a person (a status, a join...).

    telegram(settings, headers, body) / whatsapp(settings, headers, raw)
    teams(settings, authorization, body) / read_mailbox(settings)
"""

import email
import email.header
import email.utils
import hashlib
import hmac
import imaplib
import json
import re
import time
from dataclasses import dataclass, field

import jwt

from src.core.config import Settings

BOT_KEYS = "https://login.botframework.com/v1/.well-known/keys"
BOT_ISSUER = "https://api.botframework.com"
_jwks: jwt.PyJWKClient | None = None
IMAP = imaplib.IMAP4_SSL  # tests: a fake


class Refused(Exception):
    """Not from the channel it says (bad secret, signature or token)."""


@dataclass
class Incoming:
    address: str
    text: str
    label: str = ""
    ref: dict = field(default_factory=dict)
    audio: dict | None = None  # a voice note to write down first (audio.py): {id|url, mime}


_seen: dict[str, float] = {}  # the ids already handled: channels send again when slow


def first_time(key: str) -> bool:
    """False for a message already handled (a retry), for the last hour, in this process."""
    now = time.time()
    if len(_seen) > 5000:
        for k in [k for k, t in _seen.items() if now - t > 3600]:
            del _seen[k]
    if key in _seen:
        return False
    _seen[key] = now
    return True


def telegram(settings: Settings, secret: str, body: dict) -> Incoming | None:
    if not settings.telegram_secret or not hmac.compare_digest(secret, settings.telegram_secret):
        raise Refused("segredo do Telegram errado")
    msg = body.get("message") or {}
    chat, who = msg.get("chat") or {}, msg.get("from") or {}
    voice = msg.get("voice") or msg.get("audio")
    if not (msg.get("text") or voice) or chat.get("type") != "private":
        return None  # only private chats: a group is not one person
    if not first_time(f"tg:{body.get('update_id')}"):
        return None
    label = f"@{who['username']}" if who.get("username") else who.get("first_name", "")
    audio = {"id": voice["file_id"], "mime": voice.get("mime_type", "audio/ogg")} if voice else None
    return Incoming(str(chat["id"]), msg.get("text", ""), label, audio=audio)


def whatsapp(settings: Settings, signature: str, raw: bytes) -> list[Incoming]:
    expected = (
        "sha256=" + hmac.new(settings.whatsapp_app_secret.encode(), raw, hashlib.sha256).hexdigest()
    )
    if not settings.whatsapp_app_secret or not hmac.compare_digest(signature, expected):
        raise Refused("assinatura do WhatsApp errada")
    out = []
    for entry in json.loads(raw).get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value") or {}
            names = {
                c.get("wa_id"): (c.get("profile") or {}).get("name", "")
                for c in value.get("contacts", [])
            }
            for m in value.get("messages", []):
                if m.get("type") not in ("text", "audio") or not first_time(f"wa:{m.get('id')}"):
                    continue
                note = m.get("audio")
                audio = (
                    {"id": note["id"], "mime": note.get("mime_type", "audio/ogg")} if note else None
                )
                label = names.get(m["from"]) or f"+{m['from']}"
                text = (m.get("text") or {}).get("body", "")
                out.append(Incoming(m["from"], text, label, {"message": m.get("id", "")}, audio))
    return out


def slack(settings: Settings, timestamp: str, signature: str, raw: bytes) -> dict:
    """The Events API: signed with the app's signing secret, at most 5 minutes old."""
    secret = settings.slack_signing_secret
    try:
        fresh = abs(time.time() - int(timestamp)) < 300
    except ValueError:
        fresh = False
    base = f"v0:{timestamp}:".encode() + raw
    expected = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    if not secret or not fresh or not hmac.compare_digest(signature, expected):
        raise Refused("assinatura do Slack errada")
    return json.loads(raw)


def slack_message(body: dict) -> Incoming | None:
    """A direct message to the app, or a mention of it in a channel (answered in a thread)."""
    event = body.get("event") or {}
    if (
        body.get("type") != "event_callback"
        or event.get("bot_id")
        or not first_time(f"sl:{body.get('event_id')}")
    ):
        return None
    kind, sub = event.get("type"), event.get("subtype")
    direct = kind == "message" and event.get("channel_type") == "im" and sub in (None, "file_share")
    if not (direct or kind == "app_mention"):
        return None
    note = next((f for f in event.get("files") or [] if str(f.get("mimetype", "")).startswith(
        "audio/") or f.get("subtype") == "slack_audio"), None)  # fmt: skip
    text = re.sub(r"<@[A-Z0-9]+>", "", event.get("text", "")).strip()
    ref = {"channel": event.get("channel", "")}
    if not direct:
        ref["thread"] = event.get("thread_ts") or event.get("ts", "")
    audio = {"url": note.get("url_private_download") or note.get("url_private", ""),
             "mime": note.get("mimetype", "audio/mp4")} if note else None  # fmt: skip
    address = f"{body.get('team_id', '')}:{event.get('user', '')}"
    return Incoming(address, text, event.get("user", ""), ref, audio)


def discord(settings: Settings, signature: str, timestamp: str, raw: bytes) -> dict:
    """Interactions: Ed25519-signed with the application's public key."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(settings.discord_public_key))
        key.verify(bytes.fromhex(signature), timestamp.encode() + raw)
    except (InvalidSignature, ValueError) as e:
        raise Refused("assinatura do Discord errada") from e
    return json.loads(raw)


def discord_command(body: dict) -> Incoming | None:
    """/baio texto:… : the person (in a server or a direct message) and what they said."""
    data = body.get("data") or {}
    if body.get("type") != 2 or data.get("name") != "baio":
        return None
    who = (body.get("member") or {}).get("user") or body.get("user") or {}
    opts = {o.get("name"): o.get("value") for o in data.get("options") or []}
    name = who.get("global_name") or who.get("username", "")
    ref = {"interaction": body.get("token", "")}
    return Incoming(who.get("id", ""), str(opts.get("texto", "")), name, ref)


def _bot_key(token: str):
    global _jwks
    _jwks = _jwks or jwt.PyJWKClient(BOT_KEYS)
    return _jwks.get_signing_key_from_jwt(token).key


KEY = _bot_key  # tests: a function giving the fake's key


def teams(settings: Settings, authorization: str, body: dict) -> Incoming | None:
    token = authorization.removeprefix("Bearer ").strip()
    try:
        claims = jwt.decode(
            token, KEY(token), algorithms=["RS256"], audience=settings.teams_app_id,
            issuer=BOT_ISSUER, leeway=300,
        )  # fmt: skip
    except (jwt.PyJWTError, ValueError) as e:
        raise Refused("token do Teams inválido") from e
    service = body.get("serviceUrl", "")
    if claims.get("serviceurl") and claims["serviceurl"].rstrip("/") != service.rstrip("/"):
        raise Refused("o token do Teams é de outro serviço")
    if body.get("type") != "message" or not body.get("text"):
        return None
    who = body.get("from") or {}
    text = re.sub(r"<at>.*?</at>", "", body["text"]).strip()
    ref = {"service_url": service, "conversation": (body.get("conversation") or {}).get("id", "")}
    return Incoming(who.get("aadObjectId") or who.get("id", ""), text, who.get("name", ""), ref)


def _plain(msg) -> str:
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/plain" and not part.get_filename():
            text = (part.get_payload(decode=True) or b"").decode(
                part.get_content_charset() or "utf-8", "replace"
            )
            kept = []
            for line in text.splitlines():  # the reply only: not what it quotes
                if line.startswith(">") or re.match(
                    r"^(On|Em|A) .+(wrote|escreveu):$", line.strip()
                ):
                    break
                kept.append(line)
            return "\n".join(kept).strip()
    return ""


def authentic(msg) -> bool:
    """The sender's domain vouched for it (DKIM or SPF passed at our mail server)."""
    results = " ".join(msg.get_all("Authentication-Results") or []).lower()
    return "dkim=pass" in results or "spf=pass" in results


def read_mailbox(settings: Settings) -> list[Incoming]:
    """The unread emails of the BAIO's mailbox (marked read), from authentic senders."""
    cfg = settings.channel_email
    conn = IMAP(cfg["imap_host"], 993, timeout=30)
    out = []
    try:
        conn.login(cfg.get("user") or cfg["address"], cfg["password"])
        conn.select("INBOX")
        _, found = conn.search(None, "UNSEEN")
        for num in (found[0] or b"").split()[:50]:
            _, parts = conn.fetch(num, "(RFC822)")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
            msg = email.message_from_bytes(raw)
            conn.store(num, "+FLAGS", "\\Seen")
            name, address = email.utils.parseaddr(msg.get("From", ""))
            if not address or not authentic(msg):
                continue
            subject = str(
                email.header.make_header(email.header.decode_header(msg.get("Subject", "")))
            )
            text = _plain(msg) or subject
            out.append(Incoming(address.lower(), f"{subject}\n{text}".strip(), name or address,
                                {"subject": subject}))  # fmt: skip
    finally:
        conn.logout()
    return out
