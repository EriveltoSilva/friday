"""What the BAIO knows about me: the user sees, writes, corrects and deletes it, and
reviews what was learned after reading others' words (untrusted) before it is used."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import runtime
from src.agents.memory import is_sensitive, save_fact
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, utcnow
from src.core.exceptions import BadRequestException, NotFoundException
from src.identity.models import User
from src.memories.enums import MemoryTrust
from src.memories.models import UserMemory
from src.memories.repositories import MemoryRepository
from src.memories.schemas import CreateMemoryRequest, MemoryResponse, PatchMemoryRequest

SENSITIVE = "isso parece um dado sensível (número de conta, cartão, NIF): não guardo"


def _response(m: UserMemory) -> MemoryResponse:
    return MemoryResponse(
        id=m.id,
        category=m.category,
        content=m.content,
        pinned=m.pinned,
        learned=m.source_message_id is not None,
        trust=m.trust,
        created_at=m.created_at,
        updated_at=m.updated_at,
        last_used_at=m.last_used_at,
    )


class MemoryService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.memories = MemoryRepository(db)

    async def _own(self, user: User, memory_id: uuid.UUID) -> UserMemory:
        memory = await self.memories.get_owned(memory_id, user.id)
        if not memory:
            raise NotFoundException("facto não encontrado")
        return memory

    async def list_memories(self, user: User) -> list[MemoryResponse]:
        return [_response(m) for m in await self.memories.list_for_user(user.id)]

    async def create_memory(self, user: User, body: CreateMemoryRequest) -> MemoryResponse:
        memory = await save_fact(
            self.db, self.settings, user.id, body.content, body.category, pinned=body.pinned,
            trust=MemoryTrust.TRUSTED,
        )  # fmt: skip
        if memory is None:
            raise BadRequestException(SENSITIVE)
        await self.db.commit()
        await self.db.refresh(memory)
        return _response(memory)

    async def patch_memory(
        self, user: User, memory_id: uuid.UUID, body: PatchMemoryRequest
    ) -> MemoryResponse:
        memory = await self._own(user, memory_id)
        if body.content is not None and body.content.strip() != memory.content:
            if is_sensitive(body.content):
                raise BadRequestException(SENSITIVE)
            memory.content = body.content.strip()
            memory.embedding = await runtime.embed(self.settings, memory.content)
            memory.trust = MemoryTrust.TRUSTED  # now in the user's own words
        if body.category is not None:
            memory.category = body.category
        if body.pinned is not None:
            memory.pinned = body.pinned
        if body.trust is not None:
            memory.trust = body.trust
        await self.db.commit()
        await self.db.refresh(memory)
        return _response(memory)

    async def delete_memory(self, user: User, memory_id: uuid.UUID) -> None:
        (await self._own(user, memory_id)).deleted_at = utcnow()
        await self.db.commit()

    async def delete_all(self, user: User) -> None:
        await self.memories.forget_all(user.id)
        await self.db.commit()


def get_memory_service(db: DbSession, settings: SettingsDep) -> MemoryService:
    return MemoryService(db, settings)
