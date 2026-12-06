import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.connections.models import McpConnection


class ConnectionRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def mine(self, user_id: uuid.UUID) -> list[McpConnection]:
        rows = await self.db.scalars(
            select(McpConnection)
            .where(McpConnection.user_id == user_id)
            .order_by(McpConnection.name)
        )
        return list(rows)

    async def by_name(self, user_id: uuid.UUID, name: str) -> McpConnection | None:
        return await self.db.scalar(
            select(McpConnection).where(
                McpConnection.user_id == user_id, McpConnection.name == name
            )
        )

    async def get_owned(self, conn_id: uuid.UUID, user_id: uuid.UUID) -> McpConnection | None:
        conn = await self.db.get(McpConnection, conn_id)
        return conn if conn and conn.user_id == user_id else None
