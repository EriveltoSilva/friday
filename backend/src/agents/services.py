"""The persona and the organisation's rules, the tool limits, and what the models cost
(administrators only).

Every edit is a new version, active at once; any earlier version can be made active
again. With nothing saved, the agent uses the built-in persona (prompts.PERSONA).
"""

import datetime as dt
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import rates
from src.agents.models import ModelUsage, Persona, ToolLimit
from src.agents.prompts import PERSONA
from src.agents.quality import QualityService
from src.agents.repositories import PersonaRepository, ToolLimitRepository, UsageRepository
from src.agents.schemas import (
    PersonaResponse,
    ToolLimitsResponse,
    ToolLimitSummary,
    UpdatePersonaRequest,
    UpdateToolLimitsRequest,
    UsageReportResponse,
    UsageRow,
    UsageTotals,
)
from src.agents.tools import TOOLS
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, utcnow
from src.core.exceptions import BadRequestException, NotFoundException
from src.identity.models import User
from src.identity.repositories import UserRepository

BUILT_IN = PersonaResponse(
    id=None, version=0, content=PERSONA, rules="", active=True, created_at=None
)


class PersonaService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.personas = PersonaRepository(db)

    async def list_versions(self) -> list[PersonaResponse]:
        saved = [PersonaResponse.model_validate(p) for p in await self.personas.list_all()]
        builtin = BUILT_IN.model_copy(update={"active": not any(p.active for p in saved)})
        return [*saved, builtin]

    async def update(self, admin: User, body: UpdatePersonaRequest) -> PersonaResponse:
        await self.personas.deactivate_all()
        persona = Persona(
            version=await self.personas.next_version(),
            content=body.content.strip(),
            rules=body.rules.strip(),
            active=True,
            created_by=admin.id,
        )
        self.personas.add(persona)
        await self.db.commit()
        return PersonaResponse.model_validate(persona)

    async def activate(self, persona_id: uuid.UUID) -> PersonaResponse:
        persona = await self.personas.get(persona_id)
        if not persona:
            raise NotFoundException("versão não encontrada")
        await self.personas.deactivate_all()
        persona.active = True
        await self.db.commit()
        await self.db.refresh(persona)
        return PersonaResponse.model_validate(persona)

    async def use_built_in(self) -> PersonaResponse:
        await self.personas.deactivate_all()
        await self.db.commit()
        return BUILT_IN


def get_persona_service(db: DbSession) -> PersonaService:
    return PersonaService(db)


class ToolLimitService:
    """How often one user may run each tool (administrators only; agents/rates.py): the
    defaults from the settings, and what the administrator changed for that user."""

    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.limits = ToolLimitRepository(db)

    async def _user(self, user_id: uuid.UUID) -> None:
        if not await UserRepository(self.db).get(user_id):
            raise NotFoundException("utilizador não encontrado")

    async def get(self, user_id: uuid.UUID) -> ToolLimitsResponse:
        await self._user(user_id)
        base = rates.defaults(self.settings)
        rows = await self.limits.of(user_id)
        mine = {r.tool_name: rates.Rate(r.per_minute, r.per_hour) for r in rows}

        def summary(name: str) -> ToolLimitSummary:
            limit = rates.resolve(base, mine, name)
            return ToolLimitSummary(
                name=name, source=limit.source, shared=limit.shared, **limit.rate._asdict()
            )

        return ToolLimitsResponse(
            every=summary(rates.EVERY), tools=[summary(n) for n in sorted(TOOLS)]
        )

    async def update(self, user_id: uuid.UUID, body: UpdateToolLimitsRequest) -> ToolLimitsResponse:
        await self._user(user_id)
        unknown = sorted(set(body.tools) - set(TOOLS))
        if unknown:
            raise BadRequestException(f"não há ferramentas com estes nomes: {', '.join(unknown)}")
        chosen = dict(body.tools) | ({rates.EVERY: body.every} if body.every else {})
        await self.limits.replace(
            user_id,
            [ToolLimit(user_id=user_id, tool_name=n, **r.model_dump()) for n, r in chosen.items()],
        )
        await self.db.commit()
        return await self.get(user_id)

    async def reset(self, user_id: uuid.UUID) -> ToolLimitsResponse:
        """Back to the defaults: this user follows the settings again."""
        return await self.update(user_id, UpdateToolLimitsRequest())


def get_tool_limit_service(db: DbSession, settings: SettingsDep) -> ToolLimitService:
    return ToolLimitService(db, settings)


class UsageService:
    """What the models cost, for the administrator: by user, model, day and department,
    against the monthly budgets (settings.usage_user_budget, usage_department_budgets)."""

    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.usage = UsageRepository(db)

    @staticmethod
    def _row(key: str, values, label: str = "") -> UsageRow:
        calls, tin, tout, cost, errs, first, ms = values
        return UsageRow(
            key=key, label=label or key, calls=calls, tokens_in=int(tin), tokens_out=int(tout),
            cost=round(float(cost), 4), errors=errs,
            first_ms=round(first) if first is not None else None,
            ms=round(ms) if ms is not None else None,
        )  # fmt: skip

    @staticmethod
    def _against(row: UsageRow, spent: float, budget: float) -> UsageRow:
        row.month_cost, row.budget = round(spent, 4), budget
        if budget > 0:
            row.over = "over" if spent >= budget else "near" if spent >= 0.8 * budget else ""
        return row

    async def report(self, days: int) -> UsageReportResponse:
        now = utcnow()
        since = now - dt.timedelta(days=days)
        month = now.astimezone(ZoneInfo(self.settings.timezone)).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        day = func.date(func.timezone(self.settings.timezone, ModelUsage.at))
        users = {u.id: u for u in await UserRepository(self.db).list_all()}
        user_cost = await self.usage.costs(ModelUsage.user_id, month)
        dept_cost = await self.usage.costs(User.department, month, by_user=True)
        by_user = []
        for uid, *values in await self.usage.grouped(ModelUsage.user_id, since):
            user = users.get(uid)
            row = self._row(str(uid or ""), values, user.full_name if user else "Sistema")
            row.department = user.department if user else ""
            budget = self.settings.usage_user_budget if user else 0.0
            by_user.append(self._against(row, user_cost.get(uid, 0.0), budget))
        by_dept = [
            self._against(
                self._row(dept or "", values, dept or "Sem departamento"), dept_cost.get(dept, 0.0),
                self.settings.usage_department_budgets.get(dept or "", 0.0),
            )
            for dept, *values in await self.usage.grouped(User.department, since, by_user=True)
        ]  # fmt: skip
        by_model = [self._row(m, v) for m, *v in await self.usage.grouped(ModelUsage.model, since)]
        by_day = sorted(
            (self._row(str(d), v) for d, *v in await self.usage.grouped(day, since)),
            key=lambda r: r.key,
        )
        total = UsageTotals(
            calls=sum(r.calls for r in by_model), tokens_in=sum(r.tokens_in for r in by_model),
            tokens_out=sum(r.tokens_out for r in by_model),
            cost=round(sum(r.cost for r in by_model), 4), errors=sum(r.errors for r in by_model),
        )  # fmt: skip
        warnings = [
            f"{r.label}: {'passou o' if r.over == 'over' else 'chegou a 80% do'} orçamento do "
            f"mês ({r.month_cost:.2f} de {r.budget:.2f} USD)"
            for r in [*by_dept, *by_user] if r.over
        ]  # fmt: skip
        return UsageReportResponse(
            days=days, total=total, by_user=by_user, by_model=by_model, by_day=by_day,
            by_department=by_dept, warnings=warnings,
        )  # fmt: skip


def get_usage_service(db: DbSession, settings: SettingsDep) -> UsageService:
    return UsageService(db, settings)


def workspace_file(settings: Settings, user: User, area: str, path: str):
    """One of the user's files in any area (open_file shows it): the path to serve."""
    from src.agents import workspace

    if not workspace.AREA.match(area):
        raise BadRequestException("área inválida")
    try:
        return workspace.file_path(workspace.area_dir(settings, user.id, area), path)
    except workspace.WorkspaceError as e:
        raise NotFoundException(str(e)) from e


def get_quality_service(db: DbSession, settings: SettingsDep) -> QualityService:
    return QualityService(db, settings)
