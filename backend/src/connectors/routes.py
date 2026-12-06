"""GET    /connectors                         the catalog, with my accounts
POST   /connectors/{name}/connect          OAuth: {url} to go to; key/password: connected
GET    /connectors/oauth/callback          the service comes back here (no session: the
                                           signed state says who asked)
PATCH  /connectors/accounts/{id}           {enabled}: off, the agent doesn't see it
POST   /connectors/accounts/{id}/sync      read again now
POST   /connectors/accounts/{id}/push      a batch the desktop app read on the user's PC
DELETE /connectors/accounts/{id}           apagar tudo (the account and what was read)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse

from src.connectors.schemas import (
    AccountResponse,
    ConnectorSummary,
    ConnectRequest,
    ConnectResponse,
    PatchAccountRequest,
    PushRequest,
    PushResponse,
)
from src.connectors.services import ConnectorService, get_connector_service
from src.core.security import CurrentUser

router = APIRouter(prefix="/connectors", tags=["connectors"])
Service = Annotated[ConnectorService, Depends(get_connector_service)]


@router.get("")
async def catalog(user: CurrentUser, service: Service) -> list[ConnectorSummary]:
    return await service.catalog(user)


@router.get("/oauth/callback", include_in_schema=False)
async def callback(
    service: Service, state: str = "", code: str = "", error: str = ""
) -> RedirectResponse:
    return RedirectResponse(await service.callback(state, code, error), status_code=303)


@router.post("/{name}/connect")
async def connect(
    name: str, body: ConnectRequest, user: CurrentUser, service: Service
) -> ConnectResponse:
    return await service.connect(user, name, body)


@router.patch("/accounts/{account_id}")
async def switch(
    account_id: uuid.UUID, body: PatchAccountRequest, user: CurrentUser, service: Service
) -> AccountResponse:
    return await service.patch(user, account_id, body)


@router.post("/accounts/{account_id}/sync")
async def sync_now(account_id: uuid.UUID, user: CurrentUser, service: Service) -> AccountResponse:
    return await service.sync_now(user, account_id)


@router.post("/accounts/{account_id}/push")
async def push(
    account_id: uuid.UUID, body: PushRequest, user: CurrentUser, service: Service
) -> PushResponse:
    return await service.push(user, account_id, body)


@router.delete("/accounts/{account_id}", status_code=204)
async def delete_all(account_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.delete(user, account_id)
