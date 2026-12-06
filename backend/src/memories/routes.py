"""GET    /me/memories                      what the BAIO knows about me (pinned first)
POST   /me/memories {content, category?, pinned?}
PATCH  /me/memories/{id} {content?, category?, pinned?, trust?}   pinned: always in the
                                         context; trust "trusted": reviewed, may be used
DELETE /me/memories/{id}                 forget it
DELETE /me/memories                      forget everything
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from src.core.security import CurrentUser
from src.memories.schemas import CreateMemoryRequest, MemoryResponse, PatchMemoryRequest
from src.memories.services import MemoryService, get_memory_service

router = APIRouter(prefix="/me/memories", tags=["memories"])
Service = Annotated[MemoryService, Depends(get_memory_service)]


@router.get("")
async def list_memories(user: CurrentUser, service: Service) -> list[MemoryResponse]:
    return await service.list_memories(user)


@router.post("", status_code=201)
async def create_memory(
    body: CreateMemoryRequest, user: CurrentUser, service: Service
) -> MemoryResponse:
    return await service.create_memory(user, body)


@router.patch("/{memory_id}")
async def patch_memory(
    memory_id: uuid.UUID, body: PatchMemoryRequest, user: CurrentUser, service: Service
) -> MemoryResponse:
    return await service.patch_memory(user, memory_id, body)


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(memory_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.delete_memory(user, memory_id)


@router.delete("", status_code=204)
async def delete_all(user: CurrentUser, service: Service) -> None:
    await service.delete_all(user)
