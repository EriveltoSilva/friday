"""How often each user may run each tool: per minute and per hour, against runaway agents
and scraping through web_fetch or an MCP server. Counted from the audit (tbl_tool_calls,
what really ran), so every server process and worker sees the same numbers.

Where a user's limit comes from, the first that has it:
    1. that user's own, for that tool (tbl_tool_limits, set by the administrator)
    2. the settings, for that tool (BAIO_TOOL_RATES)
    3. that user's own for every tool ("*")
    4. the settings for every tool (BAIO_TOOL_RATE_PER_MINUTE / _PER_HOUR)
A new user has no rows: the settings apply, and follow them when they change. 0: no limit.

    limits_of(settings, user_id)          {tool: Limit} for the tools in TOOLS, and "*"
    too_fast(settings, user_id, tool)     the reason to refuse, or None
"""

import datetime as dt
import uuid
from typing import Literal, NamedTuple

from sqlalchemy import func, select

from src.agents.enums import ToolCallStatus
from src.agents.models import ToolCall, ToolLimit
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow

EVERY = "*"
RAN = (ToolCallStatus.DONE, ToolCallStatus.ERROR)


class Rate(NamedTuple):
    per_minute: int
    per_hour: int


class Limit(NamedTuple):
    rate: Rate
    source: Literal["user", "settings"]  # the user's own (admin), or the defaults
    shared: bool  # the limit for every tool, not one of its own


def defaults(settings: Settings) -> dict[str, Rate]:
    out = {EVERY: Rate(settings.tool_rate_per_minute, settings.tool_rate_per_hour)}
    return out | {name: Rate(*rate) for name, rate in settings.tool_rates.items()}


async def own(user_id: uuid.UUID) -> dict[str, Rate]:
    async with get_sessionmaker()() as db:
        rows = await db.scalars(select(ToolLimit).where(ToolLimit.user_id == user_id))
        return {r.tool_name: Rate(r.per_minute, r.per_hour) for r in rows}


def resolve(base: dict[str, Rate], mine: dict[str, Rate], tool_name: str) -> Limit:
    if tool_name in mine:
        return Limit(mine[tool_name], "user", tool_name == EVERY)
    if tool_name in base and tool_name != EVERY:
        return Limit(base[tool_name], "settings", False)
    if EVERY in mine:
        return Limit(mine[EVERY], "user", True)
    return Limit(base[EVERY], "settings", True)


async def too_fast(settings: Settings, user_id: uuid.UUID, tool_name: str) -> str | None:
    rate = resolve(defaults(settings), await own(user_id), tool_name).rate
    if not rate.per_minute and not rate.per_hour:
        return None
    now = utcnow()
    minute = ToolCall.created_at > now - dt.timedelta(minutes=1)
    async with get_sessionmaker()() as db:
        last_minute, last_hour = (
            await db.execute(
                select(func.count().filter(minute), func.count()).where(
                    ToolCall.user_id == user_id,
                    ToolCall.tool_name == tool_name,
                    ToolCall.status.in_(RAN),
                    ToolCall.created_at > now - dt.timedelta(hours=1),
                )
            )
        ).one()
    if rate.per_minute and last_minute >= rate.per_minute:
        return (
            f"{tool_name} já correu {last_minute} vezes no último minuto (o limite): espera um "
            "pouco ou faz de outra forma"
        )
    if rate.per_hour and last_hour >= rate.per_hour:
        return (
            f"{tool_name} já correu {last_hour} vezes na última hora (o limite): diz ao "
            "utilizador que o limite foi atingido"
        )
    return None
