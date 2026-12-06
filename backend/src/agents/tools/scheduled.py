"""Scheduled jobs (src/jobs/schedule.py): work a background agent does at set times."""

from src.agents.enums import Risk
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker


async def _do(fn: str, *args) -> dict:
    from src.jobs import schedule, services  # lazily: rule 3

    async with get_sessionmaker()() as db:
        try:
            return await getattr(schedule, fn)(db, *args)
        except services.JobError as e:
            return {"error": str(e)}


async def schedule_job(ctx: ToolContext, args: dict) -> dict:
    if ctx.agent_id:
        return {"error": "um agente não agenda trabalho"}
    return await _do("add", ctx.settings, ctx.user_id, ctx.chat_id, args)


async def list_jobs(ctx: ToolContext, args: dict) -> dict:
    return await _do("mine", ctx.settings, ctx.user_id)


async def update_job(ctx: ToolContext, args: dict) -> dict:
    return await _do("update", ctx.settings, ctx.user_id, args)


WHEN = {
    "every": {"type": "string", "enum": ["once", "hour", "day", "weekday", "week", "month"]},
    "at": {"type": "string", "description": "HH:MM, hora de Luanda (por omissão 08:00)"},
    "day": {"type": "integer", "description": "week: 0 segunda … 6 domingo; month: 1-31"},
    "date": {"type": "string", "description": "once: AAAA-MM-DD"},
}

TOOLS = [
    Tool(
        name="schedule_job",
        description=(
            "Agenda trabalho a horas certas, feito por um agente no servidor (não precisa do PC "
            "ligado); o resultado chega como notificação e nesta conversa. Ex.: «todos os dias "
            "úteis às 8, resume as notícias do setor» → every weekday, at 08:00. prompt: o que "
            "fazer, com as palavras do utilizador. type: o agente (scout por omissão)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "prompt": {"type": "string"},
                "type": {"type": "string", "enum": ["scout", "builder", "writer", "tidier"]},
                **WHEN,
            },
            "required": ["title", "prompt", "every"],
        },
        risk=Risk.WRITE,
        run=schedule_job,
        label=lambda a: f"Agendei «{a.get('title', '')}»",
    ),
    Tool(
        name="list_jobs",
        budget=6,  # asked again and again while waiting: a few looks are enough
        description="As tarefas agendadas: quando correm, a próxima vez, a última e o erro.",
        parameters={"type": "object", "properties": {}},
        risk=Risk.READ,
        run=list_jobs,
        label=lambda a: "A ver as tarefas agendadas",
    ),
    Tool(
        name="update_job",
        description=(
            "Muda uma tarefa agendada: paused (pausa/retoma), run_now (correr já), delete, "
            "ou um novo título, prompt ou horário (every, at, day, date)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "job": {"type": "string", "description": "o código ou o título"},
                "title": {"type": "string"},
                "prompt": {"type": "string"},
                "paused": {"type": "boolean"},
                "run_now": {"type": "boolean"},
                "delete": {"type": "boolean"},
                **WHEN,
            },
            "required": ["job"],
        },
        risk=Risk.WRITE,
        run=update_job,
        label=lambda a: (
            "Apaguei a tarefa agendada" if a.get("delete") else "Mudei a tarefa agendada"
        ),
    ),
]
