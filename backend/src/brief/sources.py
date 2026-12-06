"""The brief's sections, each from its own source, already as facts (title, time, who,
where it came from, what can be done). They run side by side, each with a time limit; a
source that fails leaves its section saying so and the rest goes on.

    collect(ctx) -> list[BriefSection]    in the user's order, only those with something

Sections: agenda, inbox, tasks (from the connected accounts: brief/connected.py),
attention (waiting for the user), baio (what it worked on), reminders, weather, news.
"""

import asyncio
import datetime as dt
import logging
import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from src.brief import weather as weather_api
from src.brief.activity import activity
from src.brief.schemas import ActivityItem, ActivityResponse, BriefAction, BriefItem, BriefSection
from src.core.config import Settings
from src.core.database import get_sessionmaker
from src.identity.schemas import BriefSettings

log = logging.getLogger(__name__)
TIMEOUT = 15.0  # seconds a source may take
TITLES = {
    "agenda": "Agenda de hoje",
    "inbox": "Email",
    "tasks": "Tarefas",
    "attention": "À tua espera",
    "baio": "O que o BAIO fez",
    "reminders": "Lembretes",
    "weather": "Tempo",
    "news": "Notícias",
}
MAX_NEWS = 5


@dataclass(frozen=True)
class BriefContext:
    settings: Settings
    user_id: uuid.UUID
    name: str  # how the brief calls the user
    prefs: BriefSettings
    tz: ZoneInfo
    day: dt.date

    def local(self, at: dt.datetime | None) -> str:
        if at is None:
            return ""
        at = at.astimezone(self.tz)
        if at.date() == self.day:
            return at.strftime("%H:%M")
        if at.date() == self.day - dt.timedelta(days=1):
            return f"ontem {at:%H:%M}"
        return at.strftime("%d/%m %H:%M")

    def today(self, at: dt.datetime | None) -> bool:
        return at is not None and at.astimezone(self.tz).date() == self.day


def _open(item: ActivityItem) -> BriefAction | None:
    if item.kind == "agent" and item.chat_id:  # its own conversation: the work and the report
        return BriefAction(kind="open_chat", label="Ver o agente", target=str(item.chat_id))
    if item.kind == "skill":
        return BriefAction(kind="open_skills", label="Validar")
    if item.kind == "job":
        return BriefAction(kind="open_jobs", label="Ver agendamentos")
    if item.chat_id:
        return BriefAction(kind="open_chat", label="Abrir a conversa", target=str(item.chat_id))
    return None


def attention(ctx: BriefContext, act: ActivityResponse) -> list[BriefItem]:
    items = [
        BriefItem(
            id=a.id,
            title=a.title if a.kind != "agent" else f"O agente «{a.title}» espera pelo teu sim",
            when=ctx.local(a.at),
            detail=a.detail if a.kind == "agent" else "",
            important=True,
            action=_open(a),
        )
        for a in act.waiting
    ]
    items += [
        BriefItem(
            id=a.id,
            title=f"O agente «{a.title}» falhou",
            when=ctx.local(a.at),
            detail=a.detail,
            important=True,
            action=_open(a),
        )
        for a in act.errors
    ]
    return items


def baio(ctx: BriefContext, act: ActivityResponse) -> list[BriefItem]:
    items = [
        BriefItem(
            id=a.id,
            title=f"«{a.title}» está a trabalhar",
            detail=a.detail,
            action=_open(a),
        )
        for a in act.running
    ]
    items += [
        BriefItem(
            id=a.id,
            title=f"«{a.title}» terminou",
            when=ctx.local(a.at),
            detail=a.detail,
            action=_open(a),
        )
        for a in act.recent
    ]
    items += [
        BriefItem(id=j.id, title=f"Agendado: «{j.title}»", when=ctx.local(j.at), action=_open(j))
        for j in act.upcoming
        if j.kind == "job" and ctx.today(j.at)
    ]
    return items


def reminders(ctx: BriefContext, act: ActivityResponse) -> list[BriefItem]:
    return [
        BriefItem(id=r.id, title=r.title, when=ctx.local(r.at), action=_open(r))
        for r in act.upcoming
        if r.kind == "reminder" and ctx.today(r.at)
    ]


async def weather(ctx: BriefContext) -> list[BriefItem]:
    if not ctx.prefs.city:
        return []
    w = await weather_api.forecast(ctx.prefs.city, 1)
    now, today = w["now"], (w["days"] or [{}])[0]
    items = [
        BriefItem(
            id="weather:now",
            title=f"Agora em {w['place']}: {now['temperature']} °C, {now['sky']}",
            detail=f"sensação de {now['feels_like']} °C" if now.get("feels_like") else "",
        )
    ]
    if today:
        warn = today.get("warnings") or []
        items.append(
            BriefItem(
                id="weather:today",
                title=f"Hoje: {today['sky']}, de {today['min']} a {today['max']} °C",
                detail="; ".join(warn) or f"chuva: {today.get('rain_chance') or 0}%",
                important=bool(warn),
            )
        )
    return items


async def news(ctx: BriefContext) -> list[BriefItem]:
    from src.brief import connected  # the user's own feeds first (RSS, Hacker News)

    mine = await connected.feeds(ctx)
    if not ctx.prefs.interests:
        return mine
    if not ctx.settings.gemini_api_key:
        raise RuntimeError("a pesquisa de notícias precisa da GEMINI_API_KEY no servidor")
    from src.agents.providers import gemini

    topics = ", ".join(ctx.prefs.interests)
    answer, sources = await gemini.search(
        ctx.settings,
        f"As principais notícias de hoje ({ctx.day.isoformat()}) sobre: {topics}. "
        f"No máximo {MAX_NEWS}, uma frase cada, com a fonte.",
    )
    if not answer:
        return mine
    items = [
        *mine,
        BriefItem(id="news:summary", title=f"Notícias sobre {topics}", detail=answer[:1500]),
    ]
    items += [
        BriefItem(
            id=f"news:{i}",
            title=s["title"][:200],
            action=BriefAction(kind="open_url", label="Abrir", target=s["url"]),
        )
        for i, s in enumerate(sources[:MAX_NEWS], 1)
    ]
    return items


async def _activity(ctx: BriefContext) -> ActivityResponse:
    async with get_sessionmaker()() as db:
        return await activity(db, ctx.user_id)


async def _timed(coro, what: str):
    """(result, "") or (None, why it failed): one source never stops the others."""
    try:
        return await asyncio.wait_for(coro, TIMEOUT), ""
    except TimeoutError:
        return None, f"não consegui ler {what} a tempo"
    except weather_api.WeatherError as e:
        return None, f"não consegui ler {what}: {e}"
    except Exception as e:
        log.warning("resumo: %s falhou: %s", what, e)
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            return None, f"não consegui ler {what}: o serviço atingiu o limite de pedidos"
        return None, f"não consegui ler {what}"


async def collect(ctx: BriefContext, only: list[str] | None = None) -> list[BriefSection]:
    wanted = [k for k in ctx.prefs.sections if not only or k in only]
    jobs: dict[str, object] = {}
    if {"attention", "baio", "reminders"} & set(wanted):
        jobs["activity"] = _timed(_activity(ctx), "a atividade do BAIO")
    if "weather" in wanted:
        jobs["weather"] = _timed(weather(ctx), "o tempo")
    if "news" in wanted:
        jobs["news"] = _timed(news(ctx), "as notícias")
    if {"agenda", "inbox", "tasks"} & set(wanted):
        from src.brief import connected  # it reads this module's BriefContext

        jobs["connected"] = _timed(connected.today(ctx), "as tuas contas")
    done = dict(zip(jobs, await asyncio.gather(*jobs.values()), strict=True))
    act, act_error = done.get("activity", (None, ""))
    mine, mine_error = done.get("connected", (None, ""))
    sections, told, told_mine = [], False, False
    for key in wanted:
        if key in ("agenda", "inbox", "tasks"):
            items, error = (
                ((mine or {}).get(key, []), "") if mine else ([], "" if told_mine else mine_error)
            )
            told_mine = told_mine or bool(error)
        elif key in ("attention", "baio", "reminders"):
            builder = {"attention": attention, "baio": baio, "reminders": reminders}[key]
            items, error = (builder(ctx, act), "") if act else ([], "" if told else act_error)
            told = told or bool(error)  # the three share one source: say it once
        else:
            items, error = done[key]
            items = items or []
        if items or error:
            sections.append(BriefSection(key=key, title=TITLES[key], items=items, error=error))
    return sections
