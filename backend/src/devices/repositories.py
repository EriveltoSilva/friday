import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.devices.models import Device, DevicePairing


class DeviceRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def mine(self, user_id: uuid.UUID) -> list[Device]:
        rows = await self.db.scalars(
            select(Device)
            .where(Device.user_id == user_id, Device.revoked_at.is_(None))
            .order_by(Device.created_at)
        )
        return list(rows)

    async def get_owned(self, device_id: uuid.UUID, user_id: uuid.UUID) -> Device | None:
        device = await self.db.get(Device, device_id)
        return device if device and device.user_id == user_id else None

    async def by_token(self, token_hash: str) -> Device | None:
        return await self.db.scalar(
            select(Device).where(Device.token_hash == token_hash, Device.revoked_at.is_(None))
        )

    async def open_pairing(self, user_id: uuid.UUID, now: dt.datetime) -> DevicePairing | None:
        """The user's newest code still waiting (not used, not expired)."""
        return await self.db.scalar(
            select(DevicePairing)
            .where(
                DevicePairing.user_id == user_id,
                DevicePairing.used_at.is_(None),
                DevicePairing.expires_at > now,
            )
            .order_by(DevicePairing.created_at.desc())
            .limit(1)
            .with_for_update()
        )
