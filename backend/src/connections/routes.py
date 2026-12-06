"""GET    /connections          my MCP connections
POST   /connections          add one (O meu agente): {name, url, key}
PATCH  /connections/{id}     {enabled}: switch one off or on
DELETE /connections/{id}     remove it (its key goes with it)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from src.connections.schemas import (
    ConnectionSummary,
    CreateConnectionRequest,
    PatchConnectionRequest,
)
from src.connections.services import ConnectionService, get_connection_service
from src.core.security import CurrentUser

router = APIRouter(prefix="/connections", tags=["connections"])
Service = Annotated[ConnectionService, Depends(get_connection_service)]


@router.get("")
async def my_connections(user: CurrentUser, service: Service) -> list[ConnectionSummary]:
    return await service.mine(user)


@router.post("", status_code=201)
async def add(
    body: CreateConnectionRequest, user: CurrentUser, service: Service
) -> ConnectionSummary:
    return await service.create(user, body)


@router.patch("/{conn_id}")
async def switch(
    conn_id: uuid.UUID, body: PatchConnectionRequest, user: CurrentUser, service: Service
) -> ConnectionSummary:
    return await service.patch(user, conn_id, body)


@router.delete("/{conn_id}", status_code=204)
async def remove(conn_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.delete(user, conn_id)
