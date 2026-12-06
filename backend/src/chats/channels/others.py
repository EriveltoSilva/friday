"""The other channels that call us (OpenJarvis' google_chat.py and twilio_sms.py only send;
here each also receives, checked first): Google Chat and SMS by Twilio.

    google_chat(settings, authorization, body) -> Incoming | None   Google's token (RS256,
                                                  issued by chat@system.gserviceaccount.com
                                                  for this project)
    sms(settings, signature, form, url)            Twilio's signature (HMAC-SHA1)
    send(settings, channel, address, ref, piece)   one piece, through each one's API
    LIMIT, available(settings, name), how(name)

Each answers after the webhook said 200 (services.handle), like the others: a reply in
the same thread or conversation, and the notices in a direct message.
"""

import base64
import hashlib
import hmac
import time

import jwt

from src.chats.channels.inbound import Incoming, Refused, first_time
from src.core.config import Settings

CHAT_ISSUER = "chat@system.gserviceaccount.com"
CHAT_KEYS = f"https://www.googleapis.com/service_accounts/v1/jwk/{CHAT_ISSUER}"
CHAT_API = "https://chat.googleapis.com/v1"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
CHANNELS = ("google_chat", "sms")
TITLES = {"google_chat": "Google Chat", "sms": "SMS"}
LIMIT = {"google_chat": 4000, "sms": 1500}
_jwks: jwt.PyJWKClient | None = None
_google_cache: dict = {}  # {"token", "until"}


def available(settings: Settings, name: str) -> bool:
    g, t = settings.google_chat, settings.sms_twilio
    return {
        "google_chat": bool(g.get("project_number") and g.get("service_account")),
        "sms": bool(t.get("account_sid") and t.get("auth_token") and t.get("from")),
    }.get(name, False)


def how(settings: Settings, name: str) -> str:
    number = settings.sms_twilio.get("from", "o número do BAIO")
    return {
        "google_chat": "No Google Chat, abre uma mensagem direta à app BAIO e escreve-lhe o "
        "código.",
        "sms": f"Envia o código por SMS para {number}.",
    }[name]


# ---------------------------------------------------------------- Google Chat


def _chat_key(token: str):
    global _jwks
    _jwks = _jwks or jwt.PyJWKClient(CHAT_KEYS)
    return _jwks.get_signing_key_from_jwt(token).key


KEY = _chat_key  # tests: a function giving the fake's key


def google_chat(settings: Settings, authorization: str, body: dict) -> Incoming | None:
    token = authorization.removeprefix("Bearer ").strip()
    try:
        jwt.decode(
            token,
            KEY(token),
            algorithms=["RS256"],
            issuer=CHAT_ISSUER,
            leeway=300,
            audience=str(settings.google_chat.get("project_number", "")),
        )
    except (jwt.PyJWTError, ValueError) as e:
        raise Refused("token do Google Chat inválido") from e
    # the classic event, or the Workspace add-on's (chat.messagePayload)
    payload = (body.get("chat") or {}).get("messagePayload")
    message = (payload or body).get("message") or {}
    space = (payload or body).get("space") or message.get("space") or {}
    if (payload is None and body.get("type") != "MESSAGE") or not message.get("text"):
        return None
    if not first_time(f"gc:{message.get('name')}"):
        return None
    who = message.get("sender") or {}
    text = (message.get("argumentText") or message.get("text") or "").strip()
    ref = {"space": space.get("name", "")}
    if space.get("type") not in ("DM", "DIRECT_MESSAGE") and space.get("spaceType") != (
        "DIRECT_MESSAGE"
    ):
        ref["thread"] = (message.get("thread") or {}).get("name", "")
    return Incoming(who.get("name", ""), text, who.get("displayName", ""), ref)


async def _google_token(settings: Settings) -> str:
    """The service account's token for the Chat API (a signed JWT exchanged, an hour)."""
    from src.chats.channels.adapters import _post

    if _google_cache.get("until", 0) > time.time() + 60:
        return _google_cache["token"]
    sa = settings.google_chat["service_account"]
    now = int(time.time())
    assertion = jwt.encode(
        {
            "iss": sa["client_email"],
            "scope": "https://www.googleapis.com/auth/chat.bot",
            "aud": GOOGLE_TOKEN,
            "iat": now,
            "exp": now + 3600,
        },
        sa["private_key"],
        algorithm="RS256",
    )
    r = await _post(
        GOOGLE_TOKEN,
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        },
    )
    body = r.json()
    _google_cache.update(
        token=body["access_token"], until=time.time() + body.get("expires_in", 3600)
    )
    return body["access_token"]


# ---------------------------------------------------------------- SMS (Twilio)


def twilio_signature(token: str, url: str, form: dict) -> str:
    data = url + "".join(f"{k}{form[k]}" for k in sorted(form))
    return base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def sms_url(settings: Settings) -> str:
    return settings.sms_twilio.get("url") or (
        f"{settings.public_url.rstrip('/')}/api/channels/sms/webhook"
    )


def sms(settings: Settings, signature: str, form: dict) -> Incoming | None:
    token = settings.sms_twilio.get("auth_token", "")
    expected = twilio_signature(token, sms_url(settings), form) if token else ""
    if not token or not hmac.compare_digest(signature, expected):
        raise Refused("assinatura do Twilio errada")
    sender, text = form.get("From", ""), (form.get("Body") or "").strip()
    if not sender or not text or not first_time(f"sms:{form.get('MessageSid')}"):
        return None
    return Incoming(sender, text, sender)


# ---------------------------------------------------------------- sending


async def send(settings: Settings, channel: str, address: str, ref: dict, piece: str) -> None:
    from src.chats.channels.adapters import ChannelError, _post

    if channel == "google_chat":
        space = ref.get("space")
        if not space:
            raise ChannelError("falta o espaço do Google Chat desta pessoa")
        body: dict = {"text": piece}
        params = {}
        if ref.get("thread"):
            body["thread"] = {"name": ref["thread"]}
            params["messageReplyOption"] = "REPLY_MESSAGE_FALLBACK_TO_NEW_THREAD"
        await _post(
            f"{CHAT_API}/{space}/messages",
            params=params,
            json=body,
            headers={"Authorization": f"Bearer {await _google_token(settings)}"},
        )
    elif channel == "sms":
        t = settings.sms_twilio
        await _post(
            f"https://api.twilio.com/2010-04-01/Accounts/{t['account_sid']}/Messages.json",
            auth=(t["account_sid"], t["auth_token"]),
            data={"To": address, "From": t["from"], "Body": piece},
        )
    else:
        raise ChannelError(f"canal desconhecido: {channel}")


def notice_ref(channel: str, ref: dict) -> dict:
    """What to keep from the pairing message to send the notices later (never a link that
    expires, never a room shared with others)."""
    if channel == "google_chat" and not ref.get("thread"):
        return {"space": ref.get("space", "")}  # its direct message with the app
    return {}
