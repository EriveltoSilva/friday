"""Pairing PCs with a user, and the connection they keep (WS /devices/connect).

    user (web or desktop): POST /devices/pairings -> a 6-digit code (10 minutes)
    the PC:                POST /devices/pair {username, code, name, platform} -> its token
    the PC:                WS /devices/connect?token=...   (stays connected)

The token is shown only once and kept hashed here. Five wrong codes for a user and
the code dies (a 6-digit code can't be guessed in five tries).
"""

import datetime as dt
import hashlib
import secrets
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, get_sessionmaker, utcnow
from src.core.exceptions import BadRequestException, NotFoundException
from src.devices import hub, relay
from src.devices.models import Device, DevicePairing
from src.devices.repositories import DeviceRepository
from src.devices.schemas import DeviceSummary, PairDeviceRequest, PairedResponse, PairingResponse
from src.identity.models import User
from src.identity.repositories import UserRepository

PAIRING_TTL = dt.timedelta(minutes=10)
MAX_ATTEMPTS = 5


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


async def authenticate(token: str) -> tuple[uuid.UUID, uuid.UUID, str] | None:
    """(device, user, name) for a PC's token, or None. Its own session: a connection
    lasts hours and must not hold a request's."""
    async with get_sessionmaker()() as db:
        device = await DeviceRepository(db).by_token(digest(token))
        if not device:
            return None
        device.last_seen_at = utcnow()
        await db.commit()
        return device.id, device.user_id, device.name


async def seen(device_id: uuid.UUID) -> None:
    async with get_sessionmaker()() as db:
        device = await db.get(Device, device_id)
        if device:
            device.last_seen_at = utcnow()
            await db.commit()


class DeviceService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.devices = DeviceRepository(db)

    async def start_pairing(self, user: User) -> PairingResponse:
        code = f"{secrets.randbelow(1_000_000):06d}"
        pairing = DevicePairing(
            user_id=user.id,
            code_hash=digest(f"{user.id}:{code}"),
            expires_at=utcnow() + PAIRING_TTL,
        )
        self.db.add(pairing)
        await self.db.commit()
        return PairingResponse(code=code, expires_at=pairing.expires_at)

    async def pair(self, body: PairDeviceRequest) -> PairedResponse:
        wrong = BadRequestException("código errado ou expirado: pede um novo")
        user = await UserRepository(self.db).get_by_login(body.username)
        if not user or not user.is_active:
            raise wrong
        pairing = await self.devices.open_pairing(user.id, utcnow())
        if not pairing:
            raise wrong
        if not secrets.compare_digest(pairing.code_hash, digest(f"{user.id}:{body.code}")):
            pairing.attempts += 1
            if pairing.attempts >= MAX_ATTEMPTS:
                pairing.expires_at = utcnow()  # too many tries: this code is dead
            await self.db.commit()
            raise wrong
        token = secrets.token_urlsafe(32)
        device = Device(
            user_id=user.id, name=body.name, platform=body.platform, token_hash=digest(token)
        )
        self.db.add(device)
        await self.db.flush()
        pairing.used_at = utcnow()
        pairing.device_id = device.id
        await self.db.commit()
        return PairedResponse(device_id=device.id, token=token)

    async def mine(self, user: User) -> list[DeviceSummary]:
        return [
            DeviceSummary.model_validate(d).model_copy(
                update={"online": hub.is_online(d.id) or relay.fresh(d)}
            )
            for d in await self.devices.mine(user.id)
        ]

    async def revoke(self, user: User, device_id: uuid.UUID) -> None:
        device = await self.devices.get_owned(device_id, user.id)
        if not device or device.revoked_at:
            raise NotFoundException("PC não encontrado")
        device.revoked_at = utcnow()
        instance = device.instance
        await self.db.commit()
        reason = "desligado pelo utilizador"
        if hub.local(device_id):
            await hub.close_here(device_id, reason)
        elif instance:  # connected to another process: it closes it
            await relay.send(
                instance, {"kind": "close", "device_id": str(device_id), "reason": reason}
            )

    async def stop(self, user: User) -> int:
        return await hub.stop(user.id)


def get_device_service(db: DbSession, settings: SettingsDep) -> DeviceService:
    return DeviceService(db, settings)
