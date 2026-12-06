"""The connectors read on the user's PC (catalog: device=True): Obsidian, WhatsApp exports,
Apple Notes, Calendar, Contacts, iMessage, Music and Health. Like OpenJarvis' local
connectors, but the reading happens in the desktop app (electron/connectors) and only what
was read comes here, in batches; nothing on the server ever opens the user's disk.

    push(db, settings, account, body) -> (kept, removed)
"""

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.connectors import index, sync
from src.connectors.catalog import CATALOG, KINDS
from src.connectors.http import ConnectorError, Doc
from src.connectors.models import ConnectorAccount, ConnectorItem, ConnectorSync
from src.connectors.schemas import PushRequest
from src.core.config import Settings
from src.core.database import utcnow


async def push(
    db: AsyncSession, settings: Settings, account: ConnectorAccount, body: PushRequest
) -> tuple[int, int]:
    spec = CATALOG[account.connector]
    if not spec.device:
        raise ConnectorError("este conector é lido pelo servidor")
    if body.source not in spec.sources:
        raise ConnectorError(f"{spec.title} não tem {body.source}")
    if not account.enabled:
        return 0, 0
    docs = [Doc(kind=KINDS[body.source], **i.model_dump()) for i in body.items]
    changed = await sync.keep(db, account, body.source, docs)
    await index.store(db, settings, changed)
    removed = 0
    if body.keep_only is not None:
        result = await db.execute(
            delete(ConnectorItem).where(
                ConnectorItem.account_id == account.id,
                ConnectorItem.source == body.source,
                ConnectorItem.ref.not_in(body.keep_only) if body.keep_only else True,
            )
        )
        removed = result.rowcount or 0
    state = await db.scalar(
        select(ConnectorSync).where(
            ConnectorSync.account_id == account.id, ConnectorSync.source == body.source
        )
    )
    if state is not None:
        state.last_sync, state.last_error = utcnow(), None
        state.items = await db.scalar(
            select(func.count(ConnectorItem.id)).where(
                ConnectorItem.account_id == account.id, ConnectorItem.source == body.source
            )
        )
    await db.commit()
    return len(changed), removed
