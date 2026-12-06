"""Making pages and projects (J14): check a page before delivering it, and hand a complex
coding task to the agent the user chose (Claude Code or Codex, agents/engines.py): on the
user's PC (in an authorized folder, their own account) or on the server (in a container
that sees only the agent's folder). Every run asks the user's yes first."""

import uuid

from src.agents import engines, pages, sandbox, workspace
from src.agents.enums import Risk
from src.agents.policy import Verdict
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker


async def check_page(ctx: ToolContext, args: dict) -> dict:
    folder = workspace.area_dir(ctx.settings, ctx.user_id, ctx.workspace())
    path = str(args.get("path", "") or "index.html")
    try:
        found = workspace.read_file(folder, path)
    except workspace.WorkspaceError as e:
        return {"error": str(e)}
    if "text" not in found:
        return {"error": f"{path} não é uma página de texto"}
    problems = pages.check_page(found["text"])
    return {"path": path, "ok": not problems, "problems": problems}


async def chosen(user_id: uuid.UUID) -> tuple[str, str, list[str]]:
    """The user's choice (Settings): which engine, where, and the PC's authorized folders."""
    from src.identity.services import user_settings  # lazily: rule 3

    async with get_sessionmaker()() as db:
        prefs = await user_settings(db, user_id)
    return prefs.engine, prefs.engine_where, prefs.pc_folders


def pc_folder(folders: list[str], wanted: str, area: str) -> str:
    """Where the engine works on the PC: the folder asked for, or a new one for this work
    inside the first authorized folder (the PC checks the real path either way)."""
    if wanted:
        return wanted
    sep = "\\" if "\\" in folders[0] else "/"
    return folders[0].rstrip("\\/") + sep + "BAIO" + sep + area.replace("/", "-")


async def run_builder(ctx: ToolContext, args: dict) -> dict:
    task = str(args.get("task", "")).strip()
    if not task:
        return {"error": "diz a tarefa"}
    choice, where, folders = await chosen(ctx.user_id)
    try:
        place, engine = engines.pick(
            choice, where, await engines.where_installed(ctx.settings, ctx.user_id)
        )
    except engines.EngineError as e:
        return {"error": str(e)}
    if not ctx.confirmed:
        return {"error": "o agente de código só corre com o sim do utilizador"}
    name = engines.NAMES[engine]
    if place == "pc":
        if not folders:
            return {"error": "autoriza uma pasta do PC em Definições para o agente de código"}
        from src.agents.tools.pc import _ask  # the PC, through the paired desktop app

        sent = {
            "engine": engine, "task": task, "confirmed": True, "folders": folders,
            "folder": pc_folder(folders, str(args.get("folder", "")), ctx.workspace()),
        }  # fmt: skip
        return await _ask(ctx, "engine", sent, ctx.settings.builder_timeout_s + 30)
    folder = workspace.area_dir(ctx.settings, ctx.user_id, ctx.workspace())
    out = await sandbox.run_engine(ctx.settings, folder, engine, task)
    if "error" in out:
        return out
    if out["timed_out"]:
        return {"error": f"o {name} demorou demais e foi parado", "output": out["output"]}
    return {
        "engine": name,
        "where": "server",
        "exit_code": out["exit_code"],
        "output": out["output"],
        "files": [f["path"] for f in workspace.list_files(folder)][:100],
    }


TOOLS = [
    Tool(
        name="check_page",
        description=(
            "Verifica uma página web da pasta de trabalho antes de a entregar: documento "
            "completo, CSS e JS dentro, nada carregado de fora, etiquetas fechadas. path: por "
            "omissão index.html. Corrige o que aparecer e verifica outra vez."
        ),
        parameters={"type": "object", "properties": {"path": {"type": "string"}}},
        risk=Risk.READ,
        run=check_page,
        label=lambda a: f"Verifiquei {a.get('path') or 'index.html'}",
        voice=False,
    ),
    Tool(
        name="run_builder",
        description=(
            "Entrega uma tarefa de programação complexa ao agente de código que o utilizador "
            "escolheu (Claude Code ou Codex), no PC dele ou no servidor; trabalha numa pasta "
            "e devolve o que fez. folder: no PC, uma pasta dentro das autorizadas (por omissão, "
            "uma nova para este trabalho). Se nenhum estiver disponível, diz-to: faz tu. Pede "
            "o sim do utilizador."
        ),
        parameters={
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "a tarefa, completa"},
                "folder": {"type": "string"},
            },
            "required": ["task"],
        },
        risk=Risk.WRITE,
        run=run_builder,
        label=lambda a: f"Motor de código: «{a.get('task', '')}»",
        policy=lambda a: Verdict("ask", "o agente de código escreve e corre programas"),
        voice=False,
        slow=True,
    ),
]
