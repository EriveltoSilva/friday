"""The day's brief and what comes with it (src/brief), for text and voice alike:

daily_brief(sections?, refresh?)   "briefing", "bom dia", "o que tenho hoje?"
brief_item(id)                     one point in full ("fala-me desse agente")
weather(city?, days?)              Open-Meteo, no key
my_activity()                      everything running, or that ran, for the user
remind_me(text, at | in_minutes)   a note at a time; cancel_reminder(id)
"""

import datetime as dt
import uuid
from zoneinfo import ZoneInfo

from src.agents.enums import Channel, Risk
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker
from src.core.exceptions import AppException, NotFoundException
from src.identity.schemas import BRIEF_SECTIONS

SECTIONS = list(BRIEF_SECTIONS)


def _items(sections) -> list[dict]:
    return [
        {
            "section": s.title,
            "error": s.error,
            "items": [
                {k: v for k, v in i.model_dump(exclude={"action"}).items() if v} for i in s.items
            ],
        }
        for s in sections
    ]


async def _service(ctx: ToolContext):
    from src.brief.services import BriefService
    from src.identity.repositories import UserRepository

    db = get_sessionmaker()()
    user = await UserRepository(db).get(ctx.user_id)
    if user is None:
        await db.close()
        raise NotFoundException("utilizador não encontrado")
    return db, BriefService(db, ctx.settings), user


async def daily_brief(ctx: ToolContext, args: dict) -> dict:
    only = [s for s in args.get("sections") or [] if s in SECTIONS]
    try:
        db, service, user = await _service(ctx)
    except AppException as e:
        return {"error": e.detail}
    async with db:
        try:
            kind = "evening" if args.get("evening") else "day"
            if only and kind == "day":
                return {"sections": _items(await service.partial(user, only))}
            brief = await service.today(user, bool(args.get("refresh")), kind)
        except AppException as e:
            return {"error": e.detail}
    out = {
        "day": brief.day.isoformat(),
        "kind": brief.kind,
        "show_brief": brief.kind,  # the app shows its card while the voice tells it
        "made_at": brief.updated_at.isoformat(),
        "sections": _items(brief.sections),
        "_como": "conta-o com as tuas palavras, curto; para um ponto em detalhe usa brief_item(id)",
    }
    if ctx.channel == Channel.VOICE and brief.spoken:
        out["spoken"] = brief.spoken  # ready to be said
    else:
        out["text"] = brief.text
    return out


async def brief_item(ctx: ToolContext, args: dict) -> dict:
    try:
        db, service, user = await _service(ctx)
    except AppException as e:
        return {"error": e.detail}
    async with db:
        try:
            return await service.item(user, str(args.get("id", "")))
        except AppException as e:
            return {"error": e.detail}


async def weather(ctx: ToolContext, args: dict) -> dict:
    from src.brief import weather as weather_api
    from src.brief.services import prefs_of

    city = str(args.get("city") or "").strip()
    if not city:
        async with get_sessionmaker()() as db:
            city = (await prefs_of(db, ctx.user_id)).city
    try:
        return await weather_api.forecast(city, int(args.get("days") or 1))
    except (weather_api.WeatherError, ValueError) as e:
        return {"error": str(e)}


async def holidays(ctx: ToolContext, args: dict) -> dict:
    from src.brief import holidays as days
    from src.brief.services import prefs_of

    country = str(args.get("country") or "").strip().upper()
    if not country:
        async with get_sessionmaker()() as db:
            country = (await prefs_of(db, ctx.user_id)).country
    year = int(args.get("year") or dt.date.today().year)
    try:
        found = await days.of_year(year, country)
    except days.HolidayError as e:
        return {"error": str(e)}
    return {"country": country, "year": year,
            "holidays": [{"date": d.isoformat(), "name": n} for d, n in found]}  # fmt: skip


async def my_activity(ctx: ToolContext, args: dict) -> dict:
    from src.brief.activity import activity

    async with get_sessionmaker()() as db:
        act = await activity(db, ctx.user_id)
    return act.model_dump(mode="json", exclude_none=True)


async def _when(ctx: ToolContext, args: dict) -> dt.datetime:
    from src.brief.services import prefs_of

    async with get_sessionmaker()() as db:
        tz = ZoneInfo((await prefs_of(db, ctx.user_id)).timezone or ctx.settings.timezone)
    if args.get("in_minutes") not in (None, ""):
        minutes = int(args["in_minutes"])
        if not 1 <= minutes <= 60 * 24 * 365:
            raise ValueError("in_minutes vai de 1 a 525600")
        return dt.datetime.now(tz) + dt.timedelta(minutes=minutes)
    at = dt.datetime.fromisoformat(str(args.get("at", "")).strip().replace(" ", "T"))
    return at if at.tzinfo else at.replace(tzinfo=tz)


async def remind_me(ctx: ToolContext, args: dict) -> dict:
    from src.brief.services import BriefService

    try:
        due = await _when(ctx, args)
    except (ValueError, TypeError):
        return {"error": "diz quando: at (AAAA-MM-DD HH:MM) ou in_minutes"}
    async with get_sessionmaker()() as db:
        try:
            r = await BriefService(db, ctx.settings).remind(
                ctx.user_id, ctx.chat_id, str(args.get("text", "")), due.astimezone(dt.UTC)
            )
        except AppException as e:
            return {"error": e.detail}
    return {"reminder_id": str(r.id), "text": r.text, "when": due.strftime("%Y-%m-%d %H:%M")}


async def cancel_reminder(ctx: ToolContext, args: dict) -> dict:
    from src.brief.services import BriefService

    try:
        reminder_id = uuid.UUID(str(args.get("reminder_id", "")))
    except ValueError:
        return {"error": "reminder_id inválido (vê-os em my_activity)"}
    async with get_sessionmaker()() as db:
        try:
            r = await BriefService(db, ctx.settings).cancel_reminder(ctx.user_id, reminder_id)
        except AppException as e:
            return {"error": e.detail}
    return {"cancelled": r.text}


def _obj(properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or []}


TOOLS = [
    Tool(
        name="daily_brief",
        external=True,
        description=(
            "O resumo do dia do utilizador: o que espera por ele, o que o BAIO fez e tem "
            "agendado, lembretes, o tempo e notícias dos interesses dele. Usa quando ele diz "
            "«briefing», «bom dia», «o que tenho hoje?», «resumo do dia», ou chama o "
            "assistente pelo nome e pede o dia dele. Pedir outra vez no mesmo dia dá o mesmo "
            "(refresh=true faz de novo). Para só uma parte («e o tempo?», «o que está à minha "
            "espera?»), passa sections. Cada ponto tem um id para brief_item. Ao fim do dia "
            "(«fecho do dia», «o que fiz hoje?», «o que fica para amanhã?»), evening=true."
        ),
        parameters=_obj(
            {
                "sections": {
                    "type": "array",
                    "items": {"type": "string", "enum": SECTIONS},
                    "description": "só estas secções (agora, sem guardar)",
                },
                "refresh": {"type": "boolean", "description": "fazer de novo (atualiza)"},
                "evening": {
                    "type": "boolean",
                    "description": "o fecho do dia: feito hoje, fica para amanhã, a primeira coisa",
                },
            }
        ),
        risk=Risk.READ,
        run=daily_brief,
        label=lambda args: (
            "Preparei o fecho do dia" if args.get("evening") else "Preparei o resumo do dia"
        ),
        slow=True,
    ),
    Tool(
        name="brief_item",
        external=True,
        description=(
            "Um ponto do resumo do dia em detalhe, lido de novo da origem: o relatório e o "
            "erro de um agente, o que uma confirmação espera, um agendamento, um lembrete, a "
            "previsão do tempo, as notícias. Usa quando o utilizador pergunta por um ponto "
            "(«fala-me desse agente», «porque falhou?»). Daí, uma ação pede sempre o sim dele."
        ),
        parameters=_obj(
            {
                "id": {
                    "type": "string",
                    "description": "o id do ponto (ex.: agent:…, weather:today)",
                }
            },
            ["id"],
        ),
        risk=Risk.READ,
        run=brief_item,
        label=lambda args: "Vi um ponto do resumo em detalhe",
    ),
    Tool(
        name="weather",
        description=(
            "O tempo agora e a previsão (até 7 dias), com avisos de chuva, calor, UV e vento. "
            "Sem cidade, usa a do utilizador (Definições)."
        ),
        parameters=_obj(
            {
                "city": {"type": "string", "description": "a cidade (ex.: Luanda, Benguela)"},
                "days": {"type": "integer", "description": "dias de previsão, 1 a 7"},
            }
        ),
        risk=Risk.READ,
        run=weather,
        label=lambda args: f"Vi o tempo{' em ' + str(args['city']) if args.get('city') else ''}",
        slow=True,
    ),
    Tool(
        name="holidays",
        description=(
            "Os feriados de um ano (por omissão este) e de um país (código de 2 letras; por "
            "omissão o do utilizador, Angola): para o resumo e para marcar reuniões."
        ),
        parameters=_obj({"year": {"type": "integer"}, "country": {"type": "string"}}),
        risk=Risk.READ,
        run=holidays,
        label=lambda args: (
            f"Vi os feriados{' de ' + str(args['country']) if args.get('country') else ''}"
        ),
    ),
    Tool(
        name="my_activity",
        description=(
            "Tudo o que está ou esteve a correr em nome do utilizador: agentes em fundo, "
            "confirmações e procedimentos à espera dele, agendamentos e lembretes que vêm aí, "
            "o que acabou e o que falhou nas últimas 24 horas."
        ),
        parameters=_obj({}),
        risk=Risk.READ,
        run=my_activity,
        label=lambda args: "Vi a tua atividade",
        budget=6,
    ),
    Tool(
        name="remind_me",
        description=(
            "Um lembrete simples a uma hora: avisa na web, no desktop e em voz. Mais leve do "
            "que um agendamento (não corre nenhum agente). Dá at (hora local do utilizador, "
            "AAAA-MM-DD HH:MM) ou in_minutes."
        ),
        parameters=_obj(
            {
                "text": {"type": "string", "description": "de que lembrar"},
                "at": {"type": "string", "description": "AAAA-MM-DD HH:MM"},
                "in_minutes": {"type": "integer", "description": "daqui a quantos minutos"},
            },
            ["text"],
        ),
        risk=Risk.WRITE,
        run=remind_me,
        label=lambda args: f"Lembrete: «{str(args.get('text', ''))[:80]}»",
    ),
    Tool(
        name="cancel_reminder",
        description="Cancela um lembrete que ainda não avisou (o id vem de my_activity).",
        parameters=_obj({"reminder_id": {"type": "string"}}, ["reminder_id"]),
        risk=Risk.WRITE,
        run=cancel_reminder,
        label=lambda args: "Cancelei um lembrete",
    ),
]
