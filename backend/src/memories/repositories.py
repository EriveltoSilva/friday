import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import any_word_query, utcnow
from src.memories.models import UserMemory


class MemoryRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    def _alive(self, user_id: uuid.UUID):
        return select(UserMemory).where(
            UserMemory.user_id == user_id, UserMemory.deleted_at.is_(None)
        )

    async def list_for_user(self, user_id: uuid.UUID) -> list[UserMemory]:
        query = self._alive(user_id).order_by(
            UserMemory.pinned.desc(), UserMemory.updated_at.desc()
        )
        return list((await self.db.scalars(query)).all())

    async def get_owned(self, memory_id: uuid.UUID, user_id: uuid.UUID) -> UserMemory | None:
        memory = await self.db.get(UserMemory, memory_id)
        if memory and memory.user_id == user_id and memory.deleted_at is None:
            return memory
        return None

    async def pinned(self, user_id: uuid.UUID) -> list[UserMemory]:
        query = self._alive(user_id).where(UserMemory.pinned).order_by(UserMemory.created_at)
        return list((await self.db.scalars(query)).all())

    async def search(
        self,
        user_id: uuid.UUID,
        text: str,
        embedding: list[float] | None = None,
        limit: int = 8,
    ) -> list[UserMemory]:
        """The facts closest to `text`: by meaning when there is an embedding (and the
        facts have one), by words otherwise; most recently used last."""
        found: list[UserMemory] = []
        if embedding is not None:
            query = (
                self._alive(user_id)
                .where(UserMemory.embedding.is_not(None))
                .order_by(UserMemory.embedding.cosine_distance(embedding))
                .limit(limit)
            )
            found = list((await self.db.scalars(query)).all())
        words = any_word_query(text)
        if len(found) < limit and words:
            tsquery = func.to_tsquery("portuguese", words)
            tsv = func.to_tsvector("portuguese", UserMemory.content)
            query = (
                self._alive(user_id)
                .where(tsv.op("@@")(tsquery))
                .order_by(func.ts_rank(tsv, tsquery).desc())
                .limit(limit)
            )
            for m in (await self.db.scalars(query)).all():
                if m not in found and len(found) < limit:
                    found.append(m)
        return found

    async def recent(self, user_id: uuid.UUID, limit: int) -> list[UserMemory]:
        query = self._alive(user_id).order_by(UserMemory.updated_at.desc()).limit(limit)
        return list((await self.db.scalars(query)).all())

    def add(self, memory: UserMemory) -> None:
        self.db.add(memory)

    async def touch(self, ids: list[uuid.UUID]) -> None:
        if ids:
            await self.db.execute(
                update(UserMemory).where(UserMemory.id.in_(ids)).values(last_used_at=utcnow())
            )

    async def forget_all(self, user_id: uuid.UUID) -> None:
        await self.db.execute(
            update(UserMemory)
            .where(UserMemory.user_id == user_id, UserMemory.deleted_at.is_(None))
            .values(deleted_at=utcnow())
        )
