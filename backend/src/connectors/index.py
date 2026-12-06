"""The personal index over what the connectors read: one per user, never shared.

    chunks(item) -> list[str]                 pieces by kind, with overlap
    store(db, settings, items)                 pieces written again for the items given
    search(db, settings, user_id, query, ...)  weighted RRF of the text and vector searches
    upcoming(db, user_id, start, end)          "o que vem aí": meetings in a window

How it is cut (the idea of OpenJarvis' chunker, smaller): a meeting, a task, a contact
or a file is one piece; an email or a note is cut at paragraphs into pieces of about
CHUNK characters, each starting with the last OVERLAP characters of the one before, and
each carrying its title and who, so a piece found alone still says what it is part of.

The search (as theirs, in PostgreSQL): the best pieces by text (tsvector, Portuguese) and
by meaning (pgvector, cosine), each list ranked, fused with weighted reciprocal rank
fusion (k=60): score = Σ weight / (k + rank). Without embeddings, text alone.
"""

import datetime as dt
import logging
import uuid

from sqlalchemy import Text, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.connectors.models import ConnectorChunk, ConnectorItem
from src.core import search as search_rank
from src.core.config import Settings

log = logging.getLogger(__name__)
CHUNK = 1200
OVERLAP = 150
MAX_CHUNKS = 8  # of one item
RRF_K = 60
WEIGHTS = {"text": 0.5, "vector": 0.5}
RECALL = 50  # how deep each ranker reads before fusing
SINGLE = {"event", "task", "contact", "file", "track", "health"}


def _head(item: ConnectorItem) -> str:
    bits = [item.title, f"de {item.who}" if item.who else ""]
    if item.at:
        bits.append(item.at.strftime("%Y-%m-%d %H:%M"))
    if item.people:
        bits.append("com " + ", ".join(item.people[:8]))
    return " — ".join(b for b in bits if b)


def chunks(item: ConnectorItem) -> list[str]:
    head = _head(item)
    body = " ".join((item.body or "").split()) if item.kind in SINGLE else (item.body or "").strip()
    if item.kind in SINGLE or len(body) <= CHUNK:
        return [f"{head}\n{body[: CHUNK * 2]}".strip()]
    pieces = []
    for paragraph in [p.strip() for p in body.split("\n") if p.strip()]:
        while len(paragraph) > CHUNK:  # a run with no breaks: cut at a space
            cut = paragraph.rfind(" ", 0, CHUNK)
            cut = cut if cut > CHUNK // 2 else CHUNK
            pieces.append(paragraph[:cut])
            paragraph = paragraph[cut:].strip()
        if paragraph:
            pieces.append(paragraph)
    out, current = [], ""
    for piece in pieces:
        if current and len(current) + len(piece) + 1 > CHUNK:
            out.append(current)
            current = current[-OVERLAP:]
        current = f"{current}\n{piece}".strip()
    if current:
        out.append(current)
    return [f"{head}\n{c}" for c in out[:MAX_CHUNKS]]


async def _embed(settings: Settings, texts: list[str]) -> list[list[float] | None]:
    if not settings.gemini_api_key or not texts:
        return [None] * len(texts)
    from src.agents.providers import gemini

    try:
        return list(await gemini.embed(settings, texts))
    except Exception:
        log.warning("índice pessoal: sem embeddings agora (fica a pesquisa por texto)")
        return [None] * len(texts)


async def store(db: AsyncSession, settings: Settings, items: list[ConnectorItem]) -> int:
    """The pieces of these items, written again (their content changed)."""
    if not items:
        return 0
    await db.execute(
        delete(ConnectorChunk).where(ConnectorChunk.item_id.in_([i.id for i in items]))
    )
    pieces = [(item, n, text) for item in items for n, text in enumerate(chunks(item))]
    vectors = await _embed(settings, [p[2] for p in pieces])
    for (item, n, text), vector in zip(pieces, vectors, strict=True):
        db.add(
            ConnectorChunk(
                item_id=item.id, user_id=item.user_id, idx=n, content=text, embedding=vector
            )
        )
    return len(pieces)


def fuse(
    rankings: dict[str, list[uuid.UUID]], weights: dict[str, float] | None = None
) -> list[tuple[uuid.UUID, float]]:
    """Weighted reciprocal rank fusion (core/search.py): Σ weight / (k + rank)."""
    return search_rank.fuse(rankings, weights or WEIGHTS, RRF_K)


def _filters(q, user_id: uuid.UUID, kinds, since, person):
    q = q.where(ConnectorChunk.user_id == user_id)
    if kinds or since or person:
        q = q.join(ConnectorItem, ConnectorItem.id == ConnectorChunk.item_id)
        if kinds:
            q = q.where(ConnectorItem.kind.in_(kinds))
        if since:
            q = q.where(ConnectorItem.at >= since)
        if person:
            like = f"%{person.lower()}%"
            q = q.where(
                func.lower(ConnectorItem.who).like(like)
                | func.lower(ConnectorItem.people.cast(Text)).like(like)
            )
    return q


async def search(
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    query: str,
    kinds: list[str] | None = None,
    since: dt.datetime | None = None,
    person: str = "",
    limit: int = 8,
) -> list[tuple[ConnectorItem, str, float]]:
    """(item, the best piece, score), the best first."""
    query = " ".join(query.split())[:500]
    if not query:
        return []
    tsq = func.websearch_to_tsquery("portuguese", query)
    tsv = func.to_tsvector("portuguese", ConnectorChunk.content)
    by_text = _filters(
        select(ConnectorChunk.id).where(tsv.op("@@")(tsq)).order_by(func.ts_rank(tsv, tsq).desc()),
        user_id, kinds, since, person,
    ).limit(RECALL)  # fmt: skip
    rankings = {"text": list((await db.scalars(by_text)).all())}
    vector = (await _embed(settings, [query]))[0]
    if vector:
        by_meaning = _filters(
            select(ConnectorChunk.id)
            .where(ConnectorChunk.embedding.is_not(None))
            .order_by(ConnectorChunk.embedding.cosine_distance(vector)),
            user_id, kinds, since, person,
        ).limit(RECALL)  # fmt: skip
        rankings["vector"] = list((await db.scalars(by_meaning)).all())
    fused = fuse(rankings)
    if not fused:
        return []
    found = {
        c.id: c
        for c in (
            await db.scalars(
                select(ConnectorChunk).where(
                    ConnectorChunk.id.in_([i for i, _ in fused[: limit * 4]])
                )
            )
        ).all()
    }
    out, seen = [], set()
    for chunk_id, score in fused:
        chunk = found.get(chunk_id)
        if chunk is None or chunk.item_id in seen:
            continue
        seen.add(chunk.item_id)
        item = await db.get(ConnectorItem, chunk.item_id)
        if item:
            out.append((item, chunk.content, score))
        if len(out) >= limit:
            break
    return out


async def upcoming(
    db: AsyncSession, user_id: uuid.UUID, start: dt.datetime, end: dt.datetime, kind: str = "event"
) -> list[ConnectorItem]:
    q = (
        select(ConnectorItem)
        .where(
            ConnectorItem.user_id == user_id,
            ConnectorItem.kind == kind,
            ConnectorItem.at >= start,
            ConnectorItem.at < end,
        )
        .order_by(ConnectorItem.at)
        .limit(50)
    )
    return list((await db.scalars(q)).all())
