"""An audit trail that shows any change (OpenJarvis' security/audit.py chains plain sha256,
so anyone who can write the table can rebuild it; here every link is an HMAC with a key
the database doesn't hold, and no link is ever skipped when checking).

    append(db, kind, record)   inside the writer's transaction: a run, or a tool call, as it
                               is when it ends (one global chain, one writer at a time)
    verify(db)                 every link in order: no gaps, every HMAC, and each record
                               still as its last link says; ended records with no link (ended
                               before the first link: legacy, counted apart)

A link: seq, at, kind ("run" | "tool"), ref_id, digest (sha256 of the record's fields:
never their text) and mac = HMAC(key, previous mac | seq | at | kind | ref_id | digest).
"""

import hashlib
import hmac
import json
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.enums import RunStatus, ToolCallStatus
from src.agents.models import AgentRun, AuditEntry, ToolCall
from src.core.config import get_settings
from src.core.database import utcnow

ENDED_RUNS = (RunStatus.DONE, RunStatus.FAILED, RunStatus.CANCELLED)
ENDED_CALLS = (
    ToolCallStatus.DONE, ToolCallStatus.ERROR, ToolCallStatus.REFUSED, ToolCallStatus.CANCELLED
)  # fmt: skip
BATCH = 5000


def _key() -> bytes:
    """The process's settings (never a request's), so writing and checking agree."""
    settings = get_settings()
    if settings.audit_key and (key := settings.audit_key.get_secret_value().strip()):
        return key.encode()  # an empty AUDIT_KEY= in a .env is no key
    base = settings.jwt_secret.get_secret_value() if settings.jwt_secret else "baio-dev"
    return hmac.new(base.encode(), b"baio-audit", hashlib.sha256).digest()


def _sha(value) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def digest(kind: str, record) -> str:
    """The fields that matter, as they are now (a 👍 later does not change a run's)."""
    if kind == "run":
        fields = [record.id, record.user_id, record.chat_id, record.model, record.status,
                  record.steps, record.tokens, record.error, record.outcome, record.started_at,
                  record.ended_at]  # fmt: skip
    else:
        fields = [record.id, record.user_id, record.run_id, record.tool_name, record.risk,
                  record.status, record.arguments, _sha(record.result), record.needs_confirmation,
                  record.confirmed_at, record.duration_ms]  # fmt: skip
    return _sha([kind, *fields])


def seal(key: bytes, prev: str, entry: AuditEntry) -> str:
    message = "|".join(
        [prev, str(entry.seq), entry.at.isoformat(), entry.kind, str(entry.ref_id), entry.digest]
    )
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()


async def append(db: AsyncSession, kind: str, record) -> None:
    """One link, in the caller's transaction (it commits). The lock holds until then."""
    await db.flush()  # the record has its id and final fields
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext('baio:audit'))"))
    last = (await db.execute(select(AuditEntry.seq, AuditEntry.mac).order_by(
        AuditEntry.seq.desc()).limit(1))).first()  # fmt: skip
    entry = AuditEntry(
        seq=(last.seq + 1) if last else 1,
        at=utcnow(),
        kind=kind,
        ref_id=record.id,
        digest=digest(kind, record),
    )
    entry.mac = seal(_key(), last.mac if last else "", entry)
    db.add(entry)


async def verify(db: AsyncSession) -> dict:
    key = _key()
    prev, expected, problems = "", 1, []
    latest: dict[tuple[str, uuid.UUID], str] = {}
    entries = 0
    while True:
        rows = (await db.scalars(select(AuditEntry).where(AuditEntry.seq >= expected)
                                 .order_by(AuditEntry.seq).limit(BATCH))).all()  # fmt: skip
        if not rows:
            break
        for entry in rows:
            entries += 1
            if entry.seq != expected:
                problems.append({"seq": expected, "problem": "faltam elos (apagados)"})
            if not hmac.compare_digest(entry.mac, seal(key, prev, entry)):
                problems.append({"seq": entry.seq, "problem": "o elo foi alterado"})
            prev, expected = entry.mac, entry.seq + 1
            latest[(entry.kind, entry.ref_id)] = entry.digest
    modified, unaudited, missing, legacy = [], [], 0, 0
    # what ended before the first link (before the audit existed) can't have one
    start = await db.scalar(select(AuditEntry.at).where(AuditEntry.seq == 1))
    for kind, model, ended in (("run", AgentRun, ENDED_RUNS), ("tool", ToolCall, ENDED_CALLS)):
        seen_ids = {ref for k, ref in latest if k == kind}
        when = model.ended_at if model is AgentRun else model.created_at
        for record in (await db.scalars(select(model).where(model.status.in_(ended)))).all():
            sealed = latest.get((kind, record.id))
            if sealed is None and start and (getattr(record, when.key) or start) < start:
                legacy += 1
            elif sealed is None:
                unaudited.append({"kind": kind, "id": str(record.id)})
            elif sealed != digest(kind, record):
                modified.append({"kind": kind, "id": str(record.id)})
            seen_ids.discard(record.id)
        left = list(seen_ids)  # sealed, but not ended now: changed back, or deleted
        for i in range(0, len(left), BATCH):
            back = (
                await db.scalars(select(model.id).where(model.id.in_(left[i : i + BATCH])))
            ).all()
            modified += [{"kind": kind, "id": str(r)} for r in back]
            missing += len(left[i : i + BATCH]) - len(back)  # a conversation or user removed
    checked = await db.scalar(select(func.count()).select_from(AuditEntry))
    return {
        "ok": not (problems or modified or unaudited),
        "entries": entries,
        "checked": checked or 0,
        "chain": problems[:50],
        "modified": modified[:50],
        "unaudited": unaudited[:50],
        "deleted": missing,
        "legacy": legacy,
        "at": utcnow().isoformat(),
    }
