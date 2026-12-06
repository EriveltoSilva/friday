"""Reading the connected accounts, in the worker we already have (tbl_jobs, FOR UPDATE SKIP
LOCKED), never in threads: each source of each account is a job now and then.

    enqueue_due(settings)       on every worker tick: the sources due (every
                                connector_sync_minutes, or mid-way) become jobs
    run(settings, sync_id)      one job: pages read and kept, the cursor saved after each

Like OpenJarvis' SyncEngine (checkpoint, resume), on PostgreSQL: the cursor is saved after
every page, so an interrupted read carries on where it stopped; a failure keeps the last
good cursor and says why; `last_sync` only moves when the source was read to its end.
An item is written again only when its content changed (sha256), and then its pieces
in the index too.
"""

import datetime as dt
import logging
import uuid

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.connectors import (
    dropbox,
    github,
    google,
    granola,
    graph,
    http,
    index,
    mailbox,
    notion,
    oauth,
    slack,
    spotify,
)
from src.connectors.catalog import CATALOG
from src.connectors.fitness import Oura, Strava
from src.connectors.models import ConnectorAccount, ConnectorItem, ConnectorSync
from src.connectors.news import HackerNews, Rss
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.jobs.enums import JobKind, JobStatus
from src.jobs.models import Job

log = logging.getLogger(__name__)

# who reads each connector (src/connectors/<name>.py): fetch(handle, source, cursor) -> Page.
# The device ones (catalog: device=True) have none: the desktop app reads and sends them.
READERS: dict = {
    "microsoft": graph, "microsoft_personal": graph, "google": google,
    "imap": mailbox, "gmail_imap": mailbox, "outlook_imap": mailbox,
    "dropbox": dropbox, "notion": notion, "granola": granola, "slack": slack, "github": github,
    "oura": Oura, "strava": Strava, "spotify": spotify, "rss": Rss, "hackernews": HackerNews,
}  # fmt: skip
DEVICE = tuple(name for name, spec in CATALOG.items() if spec.device)


def reader_of(name: str):
    return READERS[name]


async def handle_for(settings: Settings, account: ConnectorAccount):
    """What the reader talks through: an authorised API (OAuth), or the key and options."""
    reader = reader_of(account.connector)
    if CATALOG[account.connector].auth == "oauth":
        return reader.api(await oauth.access_token(settings, account))
    options = {**CATALOG[account.connector].preset, **(account.settings or {})}
    return reader.api(oauth.secret_of(settings, account), options)


async def keep(
    db: AsyncSession, account: ConnectorAccount, source: str, docs: list[http.Doc]
) -> list[ConnectorItem]:
    """Write what was read; the items whose content changed, for the index."""
    changed = []
    refs = [d.ref for d in docs]
    existing = {
        i.ref: i
        for i in (
            await db.scalars(
                select(ConnectorItem).where(
                    ConnectorItem.account_id == account.id,
                    ConnectorItem.source == source,
                    ConnectorItem.ref.in_(refs),
                )
            )
        ).all()
    }
    for doc in docs:
        item = existing.get(doc.ref)
        if doc.deleted:
            if item:
                await db.delete(item)
            continue
        sha = doc.sha()
        if item and item.sha256 == sha:
            continue
        if item is None:
            item = ConnectorItem(
                account_id=account.id, user_id=account.user_id, source=source, ref=doc.ref
            )
            db.add(item)
            existing[doc.ref] = item
        for key in (
            "kind",
            "title",
            "body",
            "who",
            "people",
            "at",
            "ends_at",
            "url",
            "meta",
            "important",
            "done",
        ):
            value = getattr(doc, key)
            setattr(item, key, value[:500] if key == "title" else value)
        item.sha256 = sha
        changed.append(item)
    await db.flush()
    return changed


async def run(settings: Settings, sync_id: uuid.UUID) -> int:
    """Read one source of one account, up to connector_pages_per_run pages. Items kept."""
    async with get_sessionmaker()() as db:
        sync = await db.get(ConnectorSync, sync_id)
        account = await db.get(ConnectorAccount, sync.account_id) if sync else None
        if sync is None or account is None or not account.enabled:
            return 0
        whole = sync.cursor is None or not sync.paging  # started from the beginning
        seen: set[str] = set()
        full_source = False
        count = 0
        try:
            handle = await handle_for(settings, account)
            await db.commit()  # a refreshed token is kept even if the read fails
            for _ in range(settings.connector_pages_per_run):
                page = await reader_of(account.connector).fetch(handle, sync.source, sync.cursor)
                changed = await keep(db, account, sync.source, page.docs)
                await index.store(db, settings, changed)
                seen |= {d.ref for d in page.docs if not d.deleted}
                full_source = page.full
                count += len(page.docs)
                sync.cursor, sync.paging = page.cursor, page.more
                await db.commit()  # the checkpoint: an interruption resumes here
                if not page.more:
                    break
        except http.ConnectorError as e:
            await db.rollback()
            sync = await db.get(ConnectorSync, sync_id)
            account = await db.get(ConnectorAccount, sync.account_id)
            sync.last_error = str(e)[:500]
            if isinstance(e, http.Reconnect):
                account.last_error = str(e)[:500]
            await db.commit()
            log.info("conector %s/%s: %s", account.connector, sync.source, e)
            return count
        if sync.paging:
            return count  # more to read: the next job carries on
        if full_source and whole:  # the whole source was read: what wasn't seen is gone
            await db.execute(
                delete(ConnectorItem).where(
                    ConnectorItem.account_id == account.id,
                    ConnectorItem.source == sync.source,
                    ConnectorItem.ref.not_in(seen) if seen else ConnectorItem.id.is_not(None),
                )
            )
        sync.last_sync, sync.last_error = utcnow(), None
        account.last_error = None
        sync.items = len(
            (
                await db.scalars(
                    select(ConnectorItem.id).where(
                        ConnectorItem.account_id == account.id, ConnectorItem.source == sync.source
                    )
                )
            ).all()
        )
        await db.commit()
        return count


async def enqueue(db: AsyncSession, user_id: uuid.UUID, sync_id: uuid.UUID) -> bool:
    """A job for this source, unless one is waiting or running already."""
    busy = await db.scalar(
        select(
            exists().where(
                Job.kind == JobKind.CONNECTOR,
                Job.ref_id == sync_id,
                Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
            )
        )
    )
    if busy:
        return False
    db.add(Job(user_id=user_id, kind=JobKind.CONNECTOR, ref_id=sync_id))
    return True


async def enqueue_due(settings: Settings, now: dt.datetime | None = None) -> int:
    before = (now or utcnow()) - dt.timedelta(minutes=settings.connector_sync_minutes)
    async with get_sessionmaker()() as db:
        due = (
            await db.execute(
                select(ConnectorSync.id, ConnectorAccount.user_id)
                .join(ConnectorAccount, ConnectorAccount.id == ConnectorSync.account_id)
                .where(
                    ConnectorAccount.enabled.is_(True),
                    ConnectorAccount.last_error.is_(None),
                    ConnectorAccount.connector.not_in(DEVICE),
                    or_(
                        ConnectorSync.last_sync.is_(None),
                        ConnectorSync.last_sync < before,
                        ConnectorSync.paging.is_(True),
                    ),
                    # a source that failed waits a round before trying again
                    or_(ConnectorSync.last_error.is_(None), ConnectorSync.updated_at < before),
                )
                .limit(100)
            )
        ).all()
        added = 0
        for sync_id, user_id in due:
            added += await enqueue(db, user_id, sync_id)
        await db.commit()
    return added
