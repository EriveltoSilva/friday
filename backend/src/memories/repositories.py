import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import any_word_query, utcnow
from src.core.search import fuse
from src.memories.enums import RECALLABLE
from src.memories.models import UserMemory

RECALL = 30  # how deep each ranker reads before fusing
WEIGHTS = {"vector": 0.6, "text": 0.4}  # meaning first; words find names and codes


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

    def _recallable(self, user_id: uuid.UUID):
        query = self._alive(user_id)
        return query.where(UserMemory.trust.in_(RECALLABLE))

    async def pinned(self, user_id: uuid.UUID) -> list[UserMemory]:
        """The pinned facts that may reach a prompt (an untrusted one waits for review)."""
        query = self._recallable(user_id).where(UserMemory.pinned).order_by(UserMemory.created_at)
        return list((await self.db.scalars(query)).all())

    async def search(
        self,
        user_id: uuid.UUID,
        text: str,
        embedding: list[float] | None = None,
        limit: int = 8,
        trusted_only: bool = True,
    ) -> list[UserMemory]:
        """The facts closest to `text`: by meaning (pgvector) and by words (tsvector), each
        ranked, fused with weighted RRF (core/search.py). Untrusted facts only when asked
        (`forget` looks for any)."""
        rankings: dict[str, list[uuid.UUID]] = {}
        if embedding is not None:
            query = (
                select(UserMemory.id)
                .where(UserMemory.embedding.is_not(None))
                .order_by(UserMemory.embedding.cosine_distance(embedding))
                .limit(RECALL)
            )
            rankings["vector"] = await self._ids(query, user_id, trusted_only)
        words = any_word_query(text)
        if words:
            tsquery = func.to_tsquery("portuguese", words)
            tsv = func.to_tsvector("portuguese", UserMemory.content)
            query = (
                select(UserMemory.id)
                .where(tsv.op("@@")(tsquery))
                .order_by(func.ts_rank(tsv, tsquery).desc())
                .limit(RECALL)
            )
            rankings["text"] = await self._ids(query, user_id, trusted_only)
        ids = [i for i, _ in fuse(rankings, WEIGHTS)[:limit]]
        if not ids:
            return []
        found = {m.id: m for m in (await self.db.scalars(
            select(UserMemory).where(UserMemory.id.in_(ids)))).all()}  # fmt: skip
        return [found[i] for i in ids if i in found]

    async def _ids(self, query, user_id: uuid.UUID, trusted_only: bool) -> list[uuid.UUID]:
        query = query.where(UserMemory.user_id == user_id, UserMemory.deleted_at.is_(None))
        if trusted_only:
            query = query.where(UserMemory.trust.in_(RECALLABLE))
        return list((await self.db.scalars(query)).all())

    async def recent(self, user_id: uuid.UUID, limit: int) -> list[UserMemory]:
        query = self._recallable(user_id).order_by(UserMemory.updated_at.desc()).limit(limit)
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
