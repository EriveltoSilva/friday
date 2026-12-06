"""Each user's connectors: the catalog with their accounts, connecting (OAuth or a key),
switching off, reading again now, and "apagar tudo" (the account, what was read from it
and its index: cascade). Only the user does this, on "O meu agente": the agent has no
tool to connect or disconnect anything.

    ConnectorService.catalog(user)               every connector, with the user's account
    ConnectorService.connect(user, name, body)   OAuth: the address to go to; else connected
    ConnectorService.callback(state, code)       the OAuth return: tokens sealed, read soon
    ConnectorService.patch / delete / sync_now
"""

import json
import uuid
from urllib.parse import quote

from sqlalchemy.ext.asyncio import AsyncSession

from src.connectors import device, http, oauth, sync
from src.connectors.catalog import CATALOG, Connector
from src.connectors.models import ConnectorAccount, ConnectorSync
from src.connectors.repositories import AccountRepository
from src.connectors.schemas import (
    AccountResponse,
    ConnectorSummary,
    ConnectRequest,
    ConnectResponse,
    PatchAccountRequest,
    PushRequest,
    PushResponse,
    SyncResponse,
)
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession
from src.core.exceptions import BadRequestException, NotFoundException
from src.core.security import seal
from src.identity.models import User

SECRET_FIELDS = {"key", "token", "password", "secret"}


def _back(back: str) -> str:
    """Only a path of the web app (never another site)."""
    return back if back.startswith("/") and not back.startswith("//") else "/meu-agente"


class ConnectorService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.accounts = AccountRepository(db)

    def _available(self, spec: Connector) -> bool:
        return spec.auth != "oauth" or bool(
            (self.settings.oauth_clients.get(spec.app or spec.name) or {}).get("id")
        )

    async def _account(self, account: ConnectorAccount) -> AccountResponse:
        syncs = [SyncResponse.model_validate(s) for s in await self.accounts.syncs(account.id)]
        return AccountResponse(
            id=account.id, connector=account.connector, label=account.label,
            enabled=account.enabled, last_error=account.last_error,
            created_at=account.created_at, syncs=syncs,
        )  # fmt: skip

    async def catalog(self, user: User) -> list[ConnectorSummary]:
        mine = {a.connector: a for a in await self.accounts.mine(user.id)}
        out = []
        for spec in CATALOG.values():
            account = mine.get(spec.name)
            out.append(
                ConnectorSummary(
                    name=spec.name,
                    title=spec.title,
                    group=spec.group,
                    auth=spec.auth,
                    sources=list(spec.sources),
                    hint=spec.hint,
                    fields=list(spec.fields),
                    sensitive=spec.sensitive,
                    device=spec.device,
                    mac=spec.mac,
                    available=self._available(spec),
                    account=await self._account(account) if account else None,
                )
            )
        return out

    async def _keep(
        self, user_id: uuid.UUID, name: str, secret: dict, label: str, options: dict | None = None
    ) -> ConnectorAccount:
        """The account (new, or connected again), its sources, and a first read queued."""
        spec = CATALOG[name]
        account = await self.accounts.of(user_id, name)
        if account is None:
            account = ConnectorAccount(user_id=user_id, connector=name)
            self.db.add(account)
        account.secret = seal(self.settings, json.dumps(secret))
        account.label = label[:200]
        account.scopes = list(spec.oauth.scopes) if spec.oauth else []
        account.settings = options or {}
        account.enabled, account.last_error = True, None
        await self.db.flush()
        have = {s.source for s in await self.accounts.syncs(account.id)}
        for source in spec.sources:
            if source not in have:
                self.db.add(ConnectorSync(account_id=account.id, source=source))
        await self.db.flush()
        if not spec.device:  # the desktop app reads the device ones, on its own
            for s in await self.accounts.syncs(account.id):
                s.last_error = None
                await sync.enqueue(self.db, user_id, s.id)
        await self.db.commit()
        return account

    async def connect(self, user: User, name: str, body: ConnectRequest) -> ConnectResponse:
        spec = CATALOG.get(name)
        if spec is None:
            raise NotFoundException("conector desconhecido")
        if spec.device:
            if not body.device:
                where = "num Mac" if spec.mac else "no teu PC"
                raise BadRequestException(f"este lê-se {where}: liga-o na app de desktop")
            folder = body.fields.get("folder", "")[:500]
            account = await self._keep(
                user.id, name, {}, f"{body.device} · {folder}" if folder else body.device,
                {"folder": folder} if folder else {},
            )  # fmt: skip
            return ConnectResponse(account=await self._account(account))
        try:
            if spec.auth == "oauth":
                return ConnectResponse(
                    url=oauth.start(self.settings, user.id, name, _back(body.back))
                )
            missing = [f for f in spec.fields if not body.fields.get(f, "").strip()]
            if missing and spec.auth != "none":
                raise BadRequestException(f"falta: {', '.join(missing)}")
            fields = {k: v.strip() for k, v in body.fields.items() if k in spec.fields}
            secret = {k: v for k, v in fields.items() if k in SECRET_FIELDS}
            options = {k: v for k, v in fields.items() if k not in SECRET_FIELDS}
            checked = {**spec.preset, **options}
            reader = sync.reader_of(name)
            if hasattr(reader, "check"):
                await reader.check(secret, checked)
                options |= {k: v for k, v in checked.items() if k not in spec.preset}
        except http.ConnectorError as e:
            raise BadRequestException(str(e)) from e
        label = options.get("email") or options.get("user") or options.get("host") or spec.title
        account = await self._keep(user.id, name, secret, label, options)
        return ConnectResponse(account=await self._account(account))

    async def callback(self, state: str, code: str, error: str = "") -> str:
        """The OAuth return: where to send the browser (the page, saying how it went)."""
        base = self.settings.public_url.rstrip("/")
        try:
            claims = oauth.read_state(self.settings, state)
            back = _back(claims.get("b", ""))
            if error or not code:
                return f"{base}{back}?erro={quote(error or 'cancelado')}"
            user_id, name, tokens, _ = await oauth.finish(self.settings, state, code)
        except http.ConnectorError as e:
            return f"{base}/meu-agente?erro={quote(str(e))}"
        await self._keep(user_id, name, tokens, oauth.label_of(tokens))
        return f"{base}{back}?ligado={name}"

    async def _owned(self, user: User, account_id: uuid.UUID) -> ConnectorAccount:
        account = await self.accounts.get_owned(account_id, user.id)
        if account is None:
            raise NotFoundException("conta não encontrada")
        return account

    async def patch(
        self, user: User, account_id: uuid.UUID, body: PatchAccountRequest
    ) -> AccountResponse:
        account = await self._owned(user, account_id)
        account.enabled = body.enabled
        await self.db.commit()
        return await self._account(account)

    async def delete(self, user: User, account_id: uuid.UUID) -> None:
        """Apagar tudo: the account, its sources, what was read and the index (cascade)."""
        await self.db.delete(await self._owned(user, account_id))
        await self.db.commit()

    async def push(self, user: User, account_id: uuid.UUID, body: PushRequest) -> PushResponse:
        """A batch read by the desktop app on the user's PC."""
        account = await self._owned(user, account_id)
        try:
            kept, removed = await device.push(self.db, self.settings, account, body)
        except http.ConnectorError as e:
            raise BadRequestException(str(e)) from e
        return PushResponse(kept=kept, removed=removed)

    async def sync_now(self, user: User, account_id: uuid.UUID) -> AccountResponse:
        account = await self._owned(user, account_id)
        if CATALOG[account.connector].device:
            raise BadRequestException(
                "este lê-se no teu PC: a app de desktop lê-o de 15 em 15 minutos"
            )
        for s in await self.accounts.syncs(account.id):
            s.last_error = None
            await sync.enqueue(self.db, user.id, s.id)
        await self.db.commit()
        return await self._account(account)


def get_connector_service(db: DbSession, settings: SettingsDep) -> ConnectorService:
    return ConnectorService(db, settings)
