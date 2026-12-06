"""The life of an agent run: one at a time per conversation.

    start(...)            a new run; if one is running: wait for it ("queue"), stop it
                          ("cancel") or refuse ("reject"). A run waiting for a confirmation
                          is dropped, and a run older than its time limit counts as dead.
    request_cancel(chat)  stop the running one: at once in this process, at the next
                          step from any other (the database flag)
    pause / finish        persist the outcome
    record_call / update_call   the audit of every tool (tbl_tool_calls); what was typed
                          is kept as its length (core/redact.py)
Every run and tool call is sealed in the audit chain when it ends (agents/audit.py).

The database guarantees the "one at a time": a partial unique index on running runs.
"""

import asyncio
import datetime as dt
import time
import uuid
from typing import Literal

from sqlalchemy.exc import IntegrityError

from src.agents import audit
from src.agents.enums import Channel, RunStatus, ToolCallStatus
from src.agents.models import AgentRun, ToolCall
from src.agents.repositories import RunRepository, ToolCallRepository
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.core.exceptions import ConflictException
from src.core.redact import redact_args

IfBusy = Literal["queue", "cancel", "reject"]
_cancel: dict[uuid.UUID, asyncio.Event] = {}  # run id -> stop, for the runs of this process


def _stale(run: AgentRun, settings: Settings) -> bool:
    limit = dt.timedelta(seconds=settings.agent_max_seconds + 60)
    return run.status == RunStatus.RUNNING and utcnow() - run.started_at > limit


OUTCOME = {"done": "ok", "limit": "limit", "cancelled": "cancelled", "failed": "error"}
MAX_MS = 2**31 - 1
BY_STATUS = {RunStatus.DONE: "ok", RunStatus.FAILED: "error", RunStatus.CANCELLED: "cancelled"}


async def _end(
    db, run: AgentRun, status: RunStatus, error: str | None = None, how: str = ""
) -> None:
    """A run ends: its outcome and duration, its pending calls cancelled, all sealed."""
    run.status, run.ended_at, run.state = status, utcnow(), {}
    if error is not None:
        run.error = error
    run.outcome = OUTCOME.get(how) or BY_STATUS.get(status, "error")
    ms = round((run.ended_at - run.started_at).total_seconds() * 1000)
    run.duration_ms = min(ms, MAX_MS)  # a run found dead long after: the column is an int
    for call in await RunRepository(db).cancel_pending_calls(run.id):
        await audit.append(db, "tool", call)
    await audit.append(db, "run", run)


async def _clear(chat_id: uuid.UUID, settings: Settings) -> None:
    """Drop what can't go on: runs waiting for a confirmation, runs that died."""
    async with get_sessionmaker()() as db:
        repo = RunRepository(db)
        for run in await repo.unfinished(chat_id):
            if run.status == RunStatus.WAITING:
                await _end(db, run, RunStatus.CANCELLED)
            elif _stale(run, settings):
                await _end(db, run, RunStatus.FAILED, "interrompida")
        await db.commit()


async def start(
    settings: Settings,
    chat_id: uuid.UUID,
    user_id: uuid.UUID,
    model: str,
    if_busy: IfBusy = "queue",
) -> AgentRun:
    await _clear(chat_id, settings)
    deadline = time.monotonic() + settings.agent_max_seconds
    asked_to_stop = False
    while True:
        async with get_sessionmaker()() as db:
            run = AgentRun(chat_id=chat_id, user_id=user_id, model=model, state={})
            RunRepository(db).add(run)
            try:
                await db.commit()
                _cancel[run.id] = asyncio.Event()
                return run
            except IntegrityError:
                await db.rollback()
        if if_busy == "reject" or time.monotonic() > deadline:
            raise ConflictException("ainda estou a responder à pergunta anterior")
        if if_busy == "cancel" and not asked_to_stop:
            await request_cancel(chat_id)
            asked_to_stop = True
        await asyncio.sleep(0.2)
        await _clear(chat_id, settings)


async def resume(run: AgentRun) -> None:
    """A run that waited for a confirmation runs again."""
    async with get_sessionmaker()() as db:
        saved = await RunRepository(db).get(run.id)
        assert saved
        saved.status, saved.started_at = RunStatus.RUNNING, utcnow()
        try:
            await db.commit()
        except IntegrityError as e:
            raise ConflictException("ainda estou a responder à pergunta anterior") from e
    _cancel[run.id] = asyncio.Event()


async def request_cancel(chat_id: uuid.UUID) -> bool:
    """Stop what the agent is doing in this conversation. False when it was doing nothing."""
    found = False
    async with get_sessionmaker()() as db:
        repo = RunRepository(db)
        for run in await repo.unfinished(chat_id):
            found = True
            if run.status == RunStatus.WAITING:
                await _end(db, run, RunStatus.CANCELLED)
            else:
                run.cancel_requested = True
                if event := _cancel.get(run.id):
                    event.set()
        await db.commit()
    return found


def cancelled_here(run_id: uuid.UUID) -> bool:
    event = _cancel.get(run_id)
    return bool(event and event.is_set())


async def cancelled(run_id: uuid.UUID) -> bool:
    """Asked to stop, here or from another process."""
    if cancelled_here(run_id):
        return True
    async with get_sessionmaker()() as db:
        run = await RunRepository(db).get(run_id)
        return bool(run and run.cancel_requested)


async def pause(run_id: uuid.UUID, state: dict) -> None:
    async with get_sessionmaker()() as db:
        run = await RunRepository(db).get(run_id)
        if run:
            run.status, run.state = RunStatus.WAITING, state
            run.steps, run.tokens = state.get("n_steps", 0), state.get("tokens", 0)
            await db.commit()
    _cancel.pop(run_id, None)


async def finish(
    run_id: uuid.UUID, status: RunStatus, state: dict, error: str | None = None
) -> None:
    async with get_sessionmaker()() as db:
        run = await RunRepository(db).get(run_id)
        if run:
            run.steps, run.tokens = state.get("n_steps", 0), state.get("tokens", 0)
            run.error = error
            await _end(db, run, status, how=str(state.get("status", "")))
            await db.commit()
    _cancel.pop(run_id, None)


async def record_call(
    *,
    user_id: uuid.UUID,
    chat_id: uuid.UUID | None,
    run_id: uuid.UUID | None,
    channel: Channel,
    tool_name: str,
    risk: str,
    arguments: dict,
    status: ToolCallStatus,
    result: dict | None = None,
    needs_confirmation: bool = False,
    duration_ms: int | None = None,
) -> uuid.UUID:
    async with get_sessionmaker()() as db:
        call = ToolCall(
            user_id=user_id,
            chat_id=chat_id,
            run_id=run_id,
            channel=channel,
            tool_name=tool_name,
            risk=risk,
            arguments=redact_args(arguments),  # typed text only as its length
            status=status,
            result=result,
            needs_confirmation=needs_confirmation,
            duration_ms=duration_ms,
        )
        ToolCallRepository(db).add(call)
        if status != ToolCallStatus.PENDING:
            await audit.append(db, "tool", call)
        await db.commit()
        return call.id


async def update_call(
    call_id: uuid.UUID,
    status: ToolCallStatus,
    result: dict,
    confirmed: bool,
    duration_ms: int | None = None,
) -> None:
    async with get_sessionmaker()() as db:
        call = await ToolCallRepository(db).get(call_id)
        if call:
            call.status, call.result, call.duration_ms = status, result, duration_ms
            if confirmed:
                call.confirmed_at = utcnow()
            await audit.append(db, "tool", call)
            await db.commit()
