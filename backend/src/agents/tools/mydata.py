"""The user's own data, from the accounts they connected (src/connectors): mail, calendar,
tasks, files, contacts and the personal ones. Seen by the agent only while connected
and on (tools/available.py: `needs`). Reading is free; the three actions always ask for
the user's yes, and that yes can't be skipped.

search_my_data(query, source?, since?, person?)   weighted RRF over the personal index
my_agenda(day?)        one day's meetings          my_inbox(filter?)   the newest emails
my_tasks()             open tasks, due first        my_item(id)         one in full
draft_reply(id, text)  a reply in the drafts        accept_meeting(id, response?, comment?)
complete_task(id)
"""

import datetime as dt
from zoneinfo import ZoneInfo

from src.agents.enums import Risk
from src.agents.policy import Verdict
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker


async def _tz(db, ctx: ToolContext) -> ZoneInfo:
    from src.identity.repositories import SettingsRepository
    from src.identity.schemas import SettingsResponse

    prefs = SettingsResponse.model_validate(await SettingsRepository(db).data(ctx.user_id))
    return ZoneInfo(prefs.brief.timezone or ctx.settings.timezone)


async def _with(ctx: ToolContext, fn) -> dict:
    from src.connectors import http  # lazily: rule 3

    async with get_sessionmaker()() as db:
        try:
            return await fn(db, await _tz(db, ctx))
        except http.ConnectorError as e:
            return {"error": str(e)}


def _day(text: str, tz: ZoneInfo) -> dt.date:
    today = dt.datetime.now(tz).date()
    words = {"hoje": 0, "amanhã": 1, "amanha": 1, "ontem": -1, "depois de amanhã": 2}
    text = (text or "hoje").strip().lower()
    if text in words:
        return today + dt.timedelta(days=words[text])
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        return today


async def search_my_data(ctx: ToolContext, args: dict) -> dict:
    from src.connectors import assistant

    async def run(db, tz):
        since = None
        if args.get("since"):
            try:
                since = dt.datetime.combine(
                    dt.date.fromisoformat(str(args["since"])), dt.time(), tz
                )
            except ValueError:
                return {"error": "since é uma data (AAAA-MM-DD)"}
        return await assistant.search(
            db, ctx.settings, ctx.user_id, tz, str(args.get("query", "")),
            str(args.get("source", "")), since, str(args.get("person", "")),
        )  # fmt: skip

    return await _with(ctx, run)


async def my_agenda(ctx: ToolContext, args: dict) -> dict:
    from src.connectors import assistant

    async def run(db, tz):
        day = _day(str(args.get("day", "")), tz)
        events = await assistant.agenda(db, ctx.user_id, tz, day)
        return {"day": day.isoformat(), "meetings": [assistant.short(e, tz) for e in events],
                "_nota": assistant.NOTE}  # fmt: skip

    return await _with(ctx, run)


async def my_inbox(ctx: ToolContext, args: dict) -> dict:
    from src.connectors import assistant

    async def run(db, tz):
        which = str(args.get("filter") or "unread")
        mails = await assistant.inbox(db, ctx.user_id, which)
        return {"filter": which, "emails": [assistant.short(m, tz, 200) for m in mails],
                "_nota": assistant.NOTE}  # fmt: skip

    return await _with(ctx, run)


async def my_tasks(ctx: ToolContext, args: dict) -> dict:
    from src.connectors import assistant

    async def run(db, tz):
        found = await assistant.tasks(db, ctx.user_id)
        return {"tasks": [assistant.short(t, tz, 160) for t in found], "_nota": assistant.NOTE}

    return await _with(ctx, run)


async def my_item(ctx: ToolContext, args: dict) -> dict:
    from src.connectors import assistant

    async def run(db, tz):
        found = await assistant.item(db, ctx.user_id, str(args.get("id", "")))
        return {**assistant.short(found, tz, 8000), "_nota": assistant.NOTE}

    return await _with(ctx, run)


def _act(action: str, *keys: str):
    async def run(ctx: ToolContext, args: dict) -> dict:
        from src.connectors import assistant

        async def go(db, tz):
            kw = {k: str(args.get(k, "")) for k in keys}
            if action == "answer_meeting":
                kw["response"] = kw.get("response") or "accept"
                if kw["response"] not in ("accept", "tentative", "decline"):
                    return {"error": "response: accept, tentative ou decline"}
            if action == "draft_reply" and not kw.get("text", "").strip():
                return {"error": "diz o texto da resposta"}
            return await assistant.act(
                db, ctx.settings, ctx.user_id, str(args.get("id", "")), action, **kw
            )

        return await _with(ctx, go)

    return run


async def _describe(ctx: ToolContext, args: dict, what: str) -> tuple[dict, str]:
    from src.connectors import assistant, http

    async with get_sessionmaker()() as db:
        try:
            found = await assistant.item(db, ctx.user_id, str(args.get("id", "")))
            return args, f"{what} «{found.title[:80]}»"
        except http.ConnectorError:
            return args, what


async def prepare_reply(ctx, args):
    return await _describe(ctx, args, "Deixar nos rascunhos uma resposta a")


async def prepare_meeting(ctx, args):
    verb = {"tentative": "Responder «talvez» a", "decline": "Recusar"}.get(
        args.get("response", ""), "Aceitar"
    )
    return await _describe(ctx, args, verb)


async def prepare_task(ctx, args):
    return await _describe(ctx, args, "Marcar como feita")


def ALWAYS_ASK(args: dict) -> Verdict:
    return Verdict("ask", "muda algo na tua conta: precisa do teu sim", unskippable=True)


ID = {
    "id": {
        "type": "string",
        "description": "o id, de search_my_data / my_inbox / my_agenda / my_tasks",
    }
}


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


TOOLS = [
    Tool(
        name="search_my_data",
        external=True,
        description=(
            "Pesquisa nas contas ligadas do utilizador (email, reuniões, tarefas, ficheiros, "
            "contactos, notas, mensagens): «o que disse a Ana sobre o orçamento?», «o contrato "
            "do cliente X». source: mail, calendar, tasks, files, contacts, messages, notes. "
            "since: AAAA-MM-DD. person: um nome ou email."
        ),
        parameters=_obj(
            {
                "query": {"type": "string"},
                "source": {"type": "string"},
                "since": {"type": "string"},
                "person": {"type": "string"},
            },
            ["query"],
        ),
        risk=Risk.READ,
        run=search_my_data,
        label=lambda a: f"A procurar «{a.get('query', '')}» nas tuas contas",
        needs="data",
    ),
    Tool(
        name="my_agenda",
        external=True,
        description=(
            "As reuniões de um dia (hoje, amanhã ou AAAA-MM-DD), com horas, local e quem vem."
        ),
        parameters=_obj({"day": {"type": "string"}}),
        risk=Risk.READ,
        run=my_agenda,
        label=lambda a: f"A ver a agenda de {a.get('day') or 'hoje'}",
        needs="calendar",
    ),
    Tool(
        name="my_inbox",
        external=True,
        description="Os emails mais recentes. filter: unread (por omissão), important ou all.",
        parameters=_obj({"filter": {"type": "string", "enum": ["unread", "important", "all"]}}),
        risk=Risk.READ,
        run=my_inbox,
        label=lambda a: "A ver o teu email",
        needs="mail",
    ),
    Tool(
        name="my_tasks",
        external=True,
        description="As tarefas por fazer (To Do, Google Tasks...), as que vencem primeiro.",
        parameters=_obj({}),
        risk=Risk.READ,
        run=my_tasks,
        label=lambda a: "A ver as tuas tarefas",
        needs="tasks",
    ),
    Tool(
        name="my_item",
        external=True,
        description="Um email, reunião, tarefa, ficheiro ou contacto inteiro, pelo id.",
        parameters=_obj(ID, ["id"]),
        risk=Risk.READ,
        run=my_item,
        label=lambda a: "A abrir um item das tuas contas",
        needs="data",
    ),
    Tool(
        name="draft_reply",
        description=(
            "Escreve uma resposta a um email e deixa-a nos rascunhos (não envia): o utilizador "
            "revê e envia. Pede sempre o sim dele."
        ),
        parameters=_obj(
            {**ID, "text": {"type": "string", "description": "o texto da resposta"}}, ["id", "text"]
        ),
        risk=Risk.WRITE,
        run=_act("draft_reply", "text"),
        label=lambda a: "Deixar uma resposta nos rascunhos",
        prepare=prepare_reply,
        policy=ALWAYS_ASK,
        needs="mail",
        max_args=20_000,
    ),
    Tool(
        name="accept_meeting",
        description=(
            "Responde a um convite: accept (por omissão), tentative ou decline. Pede o sim."
        ),
        parameters=_obj(
            {
                **ID,
                "response": {"type": "string", "enum": ["accept", "tentative", "decline"]},
                "comment": {"type": "string"},
            },
            ["id"],
        ),
        risk=Risk.WRITE,
        run=_act("answer_meeting", "response", "comment"),
        label=lambda a: {"decline": "Recusar a reunião", "tentative": "Responder «talvez»"}.get(
            a.get("response", ""), "Aceitar a reunião"
        ),
        prepare=prepare_meeting,
        policy=ALWAYS_ASK,
        needs="calendar",
    ),
    Tool(
        name="complete_task",
        description="Marca uma tarefa como feita, na conta dela. Pede o sim.",
        parameters=_obj(ID, ["id"]),
        risk=Risk.WRITE,
        run=_act("complete_task"),
        label=lambda a: "Marcar a tarefa como feita",
        prepare=prepare_task,
        policy=ALWAYS_ASK,
        needs="tasks",
    ),
]
