import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.connectors.models import ConnectorAccount, ConnectorSync


class AccountRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def mine(self, user_id: uuid.UUID) -> list[ConnectorAccount]:
        q = select(ConnectorAccount).where(ConnectorAccount.user_id == user_id)
        return list((await self.db.scalars(q.order_by(ConnectorAccount.created_at))).all())

    async def enabled(self, user_id: uuid.UUID) -> list[ConnectorAccount]:
        return [a for a in await self.mine(user_id) if a.enabled]

    async def of(self, user_id: uuid.UUID, connector: str) -> ConnectorAccount | None:
        return await self.db.scalar(
            select(ConnectorAccount).where(
                ConnectorAccount.user_id == user_id, ConnectorAccount.connector == connector
            )
        )

    async def get_owned(self, account_id: uuid.UUID, user_id: uuid.UUID) -> ConnectorAccount | None:
        account = await self.db.get(ConnectorAccount, account_id)
        return account if account and account.user_id == user_id else None

    async def syncs(self, account_id: uuid.UUID) -> list[ConnectorSync]:
        q = select(ConnectorSync).where(ConnectorSync.account_id == account_id)
        return list((await self.db.scalars(q.order_by(ConnectorSync.source))).all())

    async def sources_on(self, user_id: uuid.UUID) -> set[str]:
        """The sources of the user's enabled accounts (mail, calendar...): what the agent's
        tools and the brief may read."""
        q = (
            select(ConnectorSync.source)
            .join(ConnectorAccount, ConnectorAccount.id == ConnectorSync.account_id)
            .where(ConnectorAccount.user_id == user_id, ConnectorAccount.enabled.is_(True))
        )
        return set((await self.db.scalars(q)).all())
