"""Talking to the BAIO outside the app (OpenJarvis' channels, for many users): Teams,
Telegram, WhatsApp, email and a generic webhook. The same person in every channel (one
identity per channel, linked with a pairing code), the same memory, and the same answers:
each message goes through the conversation's own AnswerService, in a conversation of the
app for that channel.

    ChannelService.catalog / pair / patch / delete / webhook     O meu agente → Canais
    handle(settings, channel, incoming)    a message: paired? a written yes? or answered
    tick(settings)                         the mailbox read; the brief and alerts delivered

Voice notes are written down first (audio.py); while it thinks, Telegram shows "a
escrever…" and WhatsApp marks the message read. A message sent again by a slow channel is
handled once (inbound.first_time).

A tool that asks for a yes: an irreversible one only in the app; the others with a written
"sim <código>" (single use, 10 minutes), never a bare "sim".
"""

import datetime as dt
import hashlib
import logging
import re
import secrets
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.enums import Risk
from src.agents.tools import TOOLS
from src.chats.channels import adapters, audio, inbound, others
from src.chats.channels import format as fmt
from src.chats.channels.inbound import Incoming
from src.chats.channels.models import ChannelIdentity, ChannelPairing
from src.chats.channels.schemas import (
    ChannelsResponse,
    ChannelSummary,
    CreateWebhookRequest,
    IdentityResponse,
    PairingResponse,
    PatchIdentityRequest,
    WebhookResponse,
)
from src.chats.models import Chat
from src.chats.schemas import ConfirmToolCallRequest, SendMessageRequest
from src.chats.services.answer_services import AnswerService
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, get_sessionmaker, utcnow
from src.core.exceptions import BadRequestException, NotFoundException
from src.identity.models import User
from src.identity.repositories import SettingsRepository
from src.identity.schemas import SettingsResponse
from src.jobs.models import Notification

log = logging.getLogger(__name__)
TITLES = {  # the ones in front first (the user's priority)
    "telegram": "Telegram", "whatsapp": "WhatsApp", "slack": "Slack", "discord": "Discord",
    "webhook": "Webhook", "teams": "Microsoft Teams", "email": "Email",
    **others.TITLES,
}  # fmt: skip
PAIR_MINUTES = 10
YES_MINUTES = 10
CODE = re.compile(r"\b(\d{6})\b")
YES = re.compile(r"^\s*(sim|yes|confirmo|aprovo)\s+(\d{4})\b", re.I)
NO = re.compile(r"^\s*(n[ãa]o|no|nego|cancela)\b", re.I)
NOTICE_KINDS = ("brief", "reminder", "meeting", "email", "agent", "job")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class ChannelService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings

    async def _mine(self, user: User) -> list[ChannelIdentity]:
        found = await self.db.scalars(
            select(ChannelIdentity)
            .where(ChannelIdentity.user_id == user.id)
            .order_by(ChannelIdentity.created_at)
        )
        return list(found)

    async def catalog(self, user: User) -> ChannelsResponse:
        return ChannelsResponse(
            channels=[
                ChannelSummary(
                    name=n,
                    title=t,
                    available=adapters.available(self.settings, n),
                    how=adapters.how(self.settings, n),
                )
                for n, t in TITLES.items()
            ],
            identities=[IdentityResponse.model_validate(i) for i in await self._mine(user)],
        )

    async def pair(self, user: User, name: str) -> PairingResponse:
        if name not in TITLES or name == "webhook":
            raise NotFoundException("canal desconhecido")
        if not adapters.available(self.settings, name):
            raise BadRequestException("este canal ainda não está ativo neste servidor")
        await self.db.execute(
            delete(ChannelPairing).where(
                ChannelPairing.user_id == user.id, ChannelPairing.channel == name
            )
        )
        code = f"{secrets.randbelow(1_000_000):06d}"
        until = utcnow() + dt.timedelta(minutes=PAIR_MINUTES)
        self.db.add(ChannelPairing(user_id=user.id, channel=name, code=code, expires_at=until))
        await self.db.commit()
        return PairingResponse(
            code=code, expires_at=until, how=adapters.how(self.settings, name, code)
        )

    async def _owned(self, user: User, identity_id: uuid.UUID) -> ChannelIdentity:
        found = await self.db.get(ChannelIdentity, identity_id)
        if found is None or found.user_id != user.id:
            raise NotFoundException("canal não encontrado")
        return found

    async def patch(
        self, user: User, identity_id: uuid.UUID, body: PatchIdentityRequest
    ) -> IdentityResponse:
        found = await self._owned(user, identity_id)
        for key, value in body.model_dump(exclude_none=True).items():
            setattr(found, key, value)
        await self.db.commit()
        return IdentityResponse.model_validate(found)

    async def delete(self, user: User, identity_id: uuid.UUID) -> None:
        await self.db.delete(await self._owned(user, identity_id))
        await self.db.commit()

    async def webhook(self, user: User, body: CreateWebhookRequest) -> WebhookResponse:
        if body.url and not body.url.startswith("https://"):
            raise BadRequestException("o endereço de resposta tem de ser https")
        secret = secrets.token_urlsafe(32)
        chat = Chat(user_id=user.id, title=f"{body.label} · BAIO")
        self.db.add(chat)
        await self.db.flush()
        found = ChannelIdentity(
            user_id=user.id, channel="webhook", address=_sha(secret), label=body.label,
            chat_id=chat.id, ref={"url": body.url},
        )  # fmt: skip
        self.db.add(found)
        await self.db.commit()
        base = self.settings.public_url.rstrip("/")
        return WebhookResponse(
            identity=IdentityResponse.model_validate(found),
            inbound=f"{base}/api/channels/webhook/{secret}",
        )


def get_channel_service(db: DbSession, settings: SettingsDep) -> ChannelService:
    return ChannelService(db, settings)


# ---------------------------------------------------------------- a message arrives


async def _reply(settings: Settings, channel: str, incoming: Incoming, text: str) -> None:
    try:
        await adapters.send(settings, channel, incoming.address, incoming.ref, text)
    except (adapters.ChannelError, OSError) as e:
        log.warning("canal %s: não consegui responder: %s", channel, e)


def _kept(channel: str, ref: dict) -> dict:
    if channel == "teams":
        return ref
    return others.notice_ref(channel, ref)


async def _pair(db: AsyncSession, channel: str, incoming: Incoming) -> str:
    """A code from the app links this address to its user; else, how to do it."""
    code = CODE.search(incoming.text)
    pairing = code and await db.scalar(
        select(ChannelPairing).where(
            ChannelPairing.channel == channel,
            ChannelPairing.code == code.group(1),
            ChannelPairing.expires_at > utcnow(),
        )
    )
    if not pairing:
        return ("Ainda não te conheço. No BAIO, em O meu agente → Canais, pede um código e "
                "envia-mo aqui.")  # fmt: skip
    chat = Chat(user_id=pairing.user_id, title=f"{TITLES[channel]} · BAIO")
    db.add(chat)
    await db.flush()
    db.add(
        ChannelIdentity(
            user_id=pairing.user_id,
            channel=channel,
            address=incoming.address,
            label=incoming.label[:200],
            chat_id=chat.id,
            ref=_kept(channel, incoming.ref),  # where to write back with a notice
        )
    )
    await db.delete(pairing)
    await db.commit()
    return (f"Ligado. Sou o BAIO: fala comigo aqui como na app (a conversa fica lá também, "
            f"em «{chat.title}»). O resumo do dia e os avisos também chegam aqui.")  # fmt: skip


async def _answer(settings: Settings, identity: ChannelIdentity, text: str) -> str:
    """The app's own answer (AnswerService), in this channel's conversation."""
    async with get_sessionmaker()() as db:
        user = await db.get(User, identity.user_id)
        chat = await db.get(Chat, identity.chat_id) if identity.chat_id else None
        if chat is None:  # deleted in the app: a new one
            chat = Chat(user_id=identity.user_id, title=f"{TITLES[identity.channel]} · BAIO")
            db.add(chat)
            await db.commit()
            row = await db.get(ChannelIdentity, identity.id)
            row.chat_id = chat.id
            await db.commit()
        service = AnswerService(db, settings)
        yes = YES.match(text)
        if identity.pending_call and (yes or NO.match(text)):
            approve = bool(
                yes and yes.group(2) == identity.pending_code
                and identity.pending_until and identity.pending_until > utcnow()
            )  # fmt: skip
            if yes and not approve:
                return "Esse código não é o da ação à espera (ou já expirou). Nada foi feito."
            events = await service.confirm(
                user,
                chat.id,
                uuid.UUID(identity.pending_call),
                ConfirmToolCallRequest(approve=approve),
            )
            await _clear(identity.id)
        else:
            events = await service.ask(user, chat.id, SendMessageRequest(content=text[:20_000]))
        said, errors, waiting = [], [], None
        async for event in events:
            if event["type"] == "delta":
                said.append(event["text"])
            elif event["type"] == "error":
                errors.append(event.get("detail", ""))
            elif event["type"] == "confirm":
                waiting = event["call"]
        out = "".join(said).strip() or " ".join(e for e in errors if e) or "Pronto."
        if waiting:
            out += "\n\n" + await _ask_yes(identity, waiting, chat.title)
        return out


async def _ask_yes(identity: ChannelIdentity, call: dict, title: str) -> str:
    tool = TOOLS.get(call["name"])
    if tool is None or tool.risk == Risk.IRREVERSIBLE:
        return (f"Para «{call['label']}» preciso do teu sim na app (não se desfaz): abre a "
                f"conversa «{title}» no BAIO.")  # fmt: skip
    code = f"{secrets.randbelow(10_000):04d}"
    async with get_sessionmaker()() as db:
        row = await db.get(ChannelIdentity, identity.id)
        row.pending_call, row.pending_code = call["id"], code
        row.pending_until = utcnow() + dt.timedelta(minutes=YES_MINUTES)
        await db.commit()
    return (f"Para «{call['label']}», responde «sim {code}» (ou «não»). O código vale "
            f"{YES_MINUTES} minutos.")  # fmt: skip


async def _clear(identity_id: uuid.UUID) -> None:
    async with get_sessionmaker()() as db:
        row = await db.get(ChannelIdentity, identity_id)
        row.pending_call, row.pending_code, row.pending_until = "", "", None
        await db.commit()


async def handle(settings: Settings, channel: str, incoming: Incoming) -> None:
    """One message from a channel, answered there (runs after the webhook said 200)."""
    if not incoming.address or not (incoming.text.strip() or incoming.audio):
        return
    async with get_sessionmaker()() as db:
        identity = await db.scalar(
            select(ChannelIdentity).where(
                ChannelIdentity.channel == channel, ChannelIdentity.address == incoming.address
            )
        )
        if identity is None:
            await _reply(settings, channel, incoming, await _pair(db, channel, incoming))
            return
        if not identity.enabled:
            return
        kept = _kept(channel, incoming.ref)
        if kept and any(v and identity.ref.get(k) != v for k, v in kept.items()):
            identity.ref = {**identity.ref, **kept}  # Teams' address can move; a DM appears
            await db.commit()
        db.expunge(identity)
    if channel == "webhook":
        incoming.ref = identity.ref
    await adapters.working(settings, channel, incoming.address, incoming.ref)
    await _reply(settings, channel, incoming, await reply_to(settings, identity, incoming))


async def heard(settings: Settings, channel: str, incoming: Incoming) -> str:
    """A voice note written down ("" with nothing heard); the text as it is otherwise."""
    if not incoming.audio:
        return incoming.text
    data, mime = await audio.fetch(settings, channel, incoming.audio)
    said = await audio.transcribe(settings, data, mime)
    return f"{incoming.text}\n{said}".strip() if said else ""


async def reply_to(settings: Settings, identity: ChannelIdentity, incoming: Incoming) -> str:
    """What the BAIO answers to one message of a known person (never raises)."""
    try:
        text = await heard(settings, identity.channel, incoming)
        if not text:
            return "Não percebi a nota de voz. Podes repetir, ou escrever?"
        return await _answer(settings, identity, text)
    except audio.NoEars:
        return "Ainda não consigo ouvir notas de voz neste servidor: escreve-me, por favor."
    except Exception as e:  # said to the user, never a silence
        log.exception("canal %s", identity.channel)
        return f"Não consegui responder: {getattr(e, 'detail', None) or 'tenta outra vez'}."


async def answer_now(settings: Settings, secret: str, text: str) -> str | None:
    """The generic webhook in "wait" mode: the answer in the response itself."""
    async with get_sessionmaker()() as db:
        identity = await db.scalar(
            select(ChannelIdentity).where(
                ChannelIdentity.channel == "webhook", ChannelIdentity.address == _sha(secret)
            )
        )
        if identity is None:
            return None
        db.expunge(identity)
    if not identity.enabled or not text.strip():
        return ""
    said = await reply_to(settings, identity, Incoming(identity.address, text))
    return fmt.render("webhook", said)


async def webhook_identity(secret: str) -> Incoming | None:
    """The generic webhook: its secret (in the address) says who it is."""
    async with get_sessionmaker()() as db:
        found = await db.scalar(
            select(ChannelIdentity).where(
                ChannelIdentity.channel == "webhook", ChannelIdentity.address == _sha(secret)
            )
        )
        return Incoming(found.address, "", found.label, found.ref) if found else None


# ---------------------------------------------------------------- now and then


async def deliver(settings: Settings) -> int:
    """The notifications (the brief, reminders, alerts, agents) to the channels that want
    them, outside the quiet hours; each once."""
    sent = 0
    async with get_sessionmaker()() as db:
        identities = list(
            await db.scalars(
                select(ChannelIdentity).where(
                    ChannelIdentity.enabled.is_(True), ChannelIdentity.notify.is_(True)
                )
            )
        )
        for identity in identities:
            if identity.channel == "webhook" and not identity.ref.get("url"):
                continue  # answers in the response only: nowhere to send a notice
            since = identity.last_notice_at or identity.created_at
            notices = list(
                await db.scalars(
                    select(Notification)
                    .where(
                        Notification.user_id == identity.user_id,
                        Notification.created_at > since,
                        Notification.kind.in_(NOTICE_KINDS),
                    )
                    .order_by(Notification.created_at)
                    .limit(10)
                )
            )
            if not notices:
                continue
            identity.last_notice_at = notices[-1].created_at
            prefs = SettingsResponse.model_validate(
                await SettingsRepository(db).data(identity.user_id)
            )
            tz = ZoneInfo(prefs.brief.timezone or settings.timezone)
            await db.commit()
            if prefs.brief.quiet(dt.datetime.now(tz)):
                continue  # still in the app's list; not sent out at night
            for n in notices:
                text = f"{n.title}\n{n.body}".strip()
                try:
                    await adapters.send(settings, identity.channel, identity.address,
                                        {**identity.ref, "subject": n.title}, text)  # fmt: skip
                    sent += 1
                except (adapters.ChannelError, OSError) as e:
                    log.warning("canal %s: aviso não enviado: %s", identity.channel, e)
    return sent


_registered: set[str] = set()


async def tick(settings: Settings) -> None:
    if settings.discord_app_id and settings.discord_app_id not in _registered:
        try:
            if await adapters.register_discord(settings):
                _registered.add(settings.discord_app_id)
        except (adapters.ChannelError, OSError) as e:
            log.warning("canal discord: o comando /baio não ficou registado: %s", e)
    if adapters.available(settings, "email"):
        import asyncio

        try:
            for incoming in await asyncio.to_thread(inbound.read_mailbox, settings):
                await handle(settings, "email", incoming)
        except (OSError, inbound.imaplib.IMAP4.error) as e:
            log.warning("canal email: %s", e)
    await deliver(settings)
