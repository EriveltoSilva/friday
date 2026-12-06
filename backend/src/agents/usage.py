"""What each model call used and cost (tbl_model_usage), written in one place: the loop
records every answer's call (loop.py), `runtime.complete` every small job (titles,
memory, summaries), so no provider can forget.

    scope                                  who the small calls of this task are for (a
                                           ContextVar: {user_id, chat_id, run_id}, set by
                                           the loop; the loop's own calls pass `who`)
    cost(settings, model, tokens_in, tokens_out) -> USD   settings.model_prices
    record(settings, model, info, ms, first_ms, kind, ok, who)   one row, never failing a call
"""

import logging
import uuid
from contextvars import ContextVar

from src.agents.models import ModelUsage
from src.core.config import Settings
from src.core.database import get_sessionmaker

log = logging.getLogger(__name__)
scope: ContextVar[dict | None] = ContextVar("usage_scope", default=None)


def cost(settings: Settings, model: str, tokens_in: int, tokens_out: int) -> float:
    price = settings.model_prices.get(model)
    if not price or len(price) < 2:
        return 0.0
    return round((tokens_in * price[0] + tokens_out * price[1]) / 1_000_000, 6)


def _split(info: dict) -> tuple[int, int]:
    """(in, out): the provider's split, or all of a total counted as in."""
    tin, tout = info.get("tokens_in"), info.get("tokens_out")
    if tin is None and tout is None:
        return int(info.get("tokens") or 0), 0
    return int(tin or 0), int(tout or 0)


async def record(
    settings: Settings,
    model: str,
    info: dict,
    ms: int,
    first_ms: int | None = None,
    kind: str = "answer",
    ok: bool = True,
    who: dict | None = None,
) -> None:
    """`who` {user_id, chat_id, run_id}: given by the loop; else the task's scope."""
    who = who or scope.get() or {}
    tin, tout = _split(info)
    try:
        async with get_sessionmaker()() as db:
            db.add(
                ModelUsage(
                    user_id=_id(who.get("user_id")),
                    chat_id=_id(who.get("chat_id")),
                    run_id=_id(who.get("run_id")),
                    model=model[:96], kind=kind, tokens_in=tin, tokens_out=tout,
                    first_ms=first_ms, ms=ms, cost=cost(settings, model, tin, tout), ok=ok,
                )
            )  # fmt: skip
            await db.commit()
    except Exception:  # the answer matters more than its bookkeeping
        log.exception("registo de uso do modelo %s", model)


def _id(value) -> uuid.UUID | None:
    if value is None or isinstance(value, uuid.UUID):
        return value
    return uuid.UUID(str(value))
