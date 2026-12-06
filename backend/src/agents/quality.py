"""The admin's Qualidade tab (O9; OpenJarvis' traces and evals, kept to what a bank's
administrator reads): how each tool and each model does, the user's 👍/👎, every run as a
timeline (its model calls and tool calls, arguments redacted), and the audit chain checked.

    QualityService.stats(days)       per tool: calls, errors, refusals, time; per model:
                                     runs, outcomes, ratings, time, tokens, first word
    QualityService.runs(query)       the latest runs (by user, outcome, rating)
    QualityService.run(id)           one run's timeline
    QualityService.verify()          audit.verify: the chain intact, nothing changed
"""

import datetime as dt
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import audit
from src.agents.enums import ToolCallStatus
from src.agents.models import AgentRun, AuditEntry, ModelUsage, ToolCall
from src.agents.schemas import (
    AuditCheckResponse,
    ModelStatsRow,
    QualityStatsResponse,
    RunDetailResponse,
    RunEvent,
    RunSummary,
    ToolStatsRow,
)
from src.core.config import Settings
from src.core.database import utcnow
from src.core.exceptions import NotFoundException
from src.core.redact import redact, redact_args
from src.identity.models import User


def _avg(value) -> int | None:
    return round(value) if value is not None else None


def _count(cond):
    return func.count().filter(cond)


class QualityService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings

    async def stats(self, days: int) -> QualityStatsResponse:
        since = utcnow() - dt.timedelta(days=days)
        tools = await self._tools(since)
        models = await self._models(since)
        runs = sum(m.runs for m in models)
        up, down = sum(m.up for m in models), sum(m.down for m in models)
        rated = up + down
        return QualityStatsResponse(
            days=days,
            runs=runs,
            rated=rated,
            up=up,
            down=down,
            satisfaction=round(up / rated, 3) if rated else None,
            tools=tools,
            models=models,
        )

    async def _tools(self, since: dt.datetime) -> list[ToolStatsRow]:
        status = ToolCall.status
        query = (
            select(
                ToolCall.tool_name,
                func.count(),
                _count(status == ToolCallStatus.ERROR),
                _count(status == ToolCallStatus.REFUSED),
                _count(status == ToolCallStatus.CANCELLED),
                _count(ToolCall.needs_confirmation.is_(True)),
                func.avg(ToolCall.duration_ms),
            )
            .where(ToolCall.created_at >= since)
            .group_by(ToolCall.tool_name)
            .order_by(func.count().desc())
        )
        return [
            ToolStatsRow(
                tool=name,
                calls=calls,
                errors=errors,
                refused=refused,
                cancelled=cancelled,
                asked=asked,
                error_rate=round(errors / calls, 3) if calls else 0.0,
                avg_ms=_avg(ms),
            )
            for name, calls, errors, refused, cancelled, asked, ms in await self.db.execute(query)
        ]

    async def _models(self, since: dt.datetime) -> list[ModelStatsRow]:
        first = dict(
            (
                await self.db.execute(
                    select(ModelUsage.model, func.avg(ModelUsage.first_ms))
                    .where(ModelUsage.at >= since, ModelUsage.kind == "answer")
                    .group_by(ModelUsage.model)
                )
            ).all()
        )
        outcome = AgentRun.outcome
        query = (
            select(
                AgentRun.model,
                func.count(),
                _count(outcome == "ok"),
                _count(outcome == "error"),
                _count(outcome == "limit"),
                _count(outcome == "cancelled"),
                _count(AgentRun.rating == 1),
                _count(AgentRun.rating == -1),
                func.avg(AgentRun.duration_ms),
                func.avg(AgentRun.tokens),
            )
            .where(AgentRun.started_at >= since, AgentRun.ended_at.is_not(None))
            .group_by(AgentRun.model)
            .order_by(func.count().desc())
        )
        rows = []
        for model, runs, ok, err, lim, canc, up, down, ms, tokens in await self.db.execute(query):
            rows.append(
                ModelStatsRow(
                    model=model,
                    runs=runs,
                    ok=ok,
                    errors=err,
                    limits=lim,
                    cancelled=canc,
                    up=up,
                    down=down,
                    avg_ms=_avg(ms),
                    avg_tokens=_avg(tokens),
                    first_ms=_avg(first.get(model)),
                )
            )
        return rows

    def _summary(self, run: AgentRun, user: str, tools: int) -> RunSummary:
        return RunSummary(
            id=run.id,
            user=user,
            chat_id=run.chat_id,
            model=run.model,
            status=run.status,
            outcome=run.outcome,
            rating=run.rating,
            steps=run.steps,
            tokens=run.tokens,
            duration_ms=run.duration_ms,
            tools=tools,
            started_at=run.started_at,
        )

    async def runs(
        self,
        user_id: uuid.UUID | None = None,
        outcome: str | None = None,
        rating: int | None = None,
        limit: int = 50,
    ) -> list[RunSummary]:
        calls = (
            select(func.count())
            .where(ToolCall.run_id == AgentRun.id)
            .correlate(AgentRun)
            .scalar_subquery()
        )
        query = select(AgentRun, User.email, calls).join(User, User.id == AgentRun.user_id)
        if user_id:
            query = query.where(AgentRun.user_id == user_id)
        if outcome:
            query = query.where(AgentRun.outcome == outcome)
        if rating is not None:  # 0: not rated
            query = query.where(AgentRun.rating == rating if rating else AgentRun.rating.is_(None))
        query = query.order_by(AgentRun.started_at.desc()).limit(limit)
        return [self._summary(r, email, n) for r, email, n in await self.db.execute(query)]

    async def run(self, run_id: uuid.UUID) -> RunDetailResponse:
        row = (
            await self.db.execute(
                select(AgentRun, User.email)
                .join(User, User.id == AgentRun.user_id)
                .where(AgentRun.id == run_id)
            )
        ).first()
        if not row:
            raise NotFoundException("execução não encontrada")
        run, email = row
        events = [
            RunEvent(
                at=u.at,
                kind="model",
                name=u.model,
                status="ok" if u.ok else "error",
                ms=u.ms,
                tokens_in=u.tokens_in,
                tokens_out=u.tokens_out,
            )
            for u in await self.db.scalars(select(ModelUsage).where(ModelUsage.run_id == run_id))
        ]
        calls = list(await self.db.scalars(select(ToolCall).where(ToolCall.run_id == run_id)))
        for c in calls:
            error = (c.result or {}).get("error") if isinstance(c.result, dict) else None
            events.append(
                RunEvent(
                    at=c.created_at,
                    kind="tool",
                    name=c.tool_name,
                    status=c.status,
                    ms=c.duration_ms,
                    risk=c.risk,
                    arguments=redact_args(c.arguments or {}),
                    error=redact(str(error))[:300] if error else None,
                    confirmed=c.confirmed_at is not None if c.needs_confirmation else None,
                )
            )
        events.sort(key=lambda e: e.at)
        sealed = await self.db.scalar(
            select(AuditEntry.digest)
            .where(AuditEntry.kind == "run", AuditEntry.ref_id == run_id)
            .order_by(AuditEntry.seq.desc())
            .limit(1)
        )
        return RunDetailResponse(
            run=self._summary(run, email, len(calls)),
            error=redact(run.error)[:500] if run.error else None,
            sealed=sealed is not None and sealed == audit.digest("run", run),
            events=events,
        )

    async def verify(self) -> AuditCheckResponse:
        return AuditCheckResponse(**await audit.verify(self.db))
