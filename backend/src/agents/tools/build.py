"""Making pages and projects (J14): check a page before delivering it, and hand a coding
task to the engine the user chose (Claude Code or Codex, agents/engines.py), which runs
without a window in the work folder.

The engine runs on the server, outside the sandbox (it needs the network for its own
model), so every run asks the user's yes first; it only sees the work folder."""

import asyncio
import os
import shlex

from src.agents import engines, pages, workspace
from src.agents.enums import Risk
from src.agents.policy import Verdict
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker

MAX_OUTPUT = 20_000
OUR_SECRETS = {"JWT_SECRET", "GEMINI_API_KEY", "DEEPSEEK_API_KEY", "DATABASE_URL"}


def engine_env(environ: dict) -> dict:
    """The server's environment without our settings and keys: the engine brings its own."""
    return {k: v for k, v in environ.items() if not k.startswith("BAIO_") and k not in OUR_SECRETS}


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


def builder_args(command: str, task: str) -> list[str]:
    """The engine's command line: the task as one argument, never through a shell."""
    return [task if part == "{task}" else part for part in shlex.split(command)]


async def chosen(ctx: ToolContext) -> str:
    """The user's choice of engine (Settings), "auto" when none."""
    from src.identity.repositories import SettingsRepository  # lazily: rule 3

    async with get_sessionmaker()() as db:
        data = await SettingsRepository(db).data(ctx.user_id)
    return str(data.get("engine") or "auto")


async def run_builder(ctx: ToolContext, args: dict) -> dict:
    task = str(args.get("task", "")).strip()
    if not task:
        return {"error": "diz a tarefa"}
    try:
        name, command = engines.pick(ctx.settings, await chosen(ctx))
    except engines.EngineError as e:
        return {"error": str(e)}
    if not ctx.confirmed:
        return {"error": "o motor de código só corre com o sim do utilizador"}
    folder = workspace.area_dir(ctx.settings, ctx.user_id, ctx.workspace())
    proc = await asyncio.create_subprocess_exec(
        *builder_args(command, task),
        cwd=folder,
        env=engine_env(dict(os.environ)),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), ctx.settings.builder_timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return {"error": f"o {name} demorou demais e foi parado"}
    text = out.decode("utf-8", errors="replace")
    return {
        "engine": name,
        "exit_code": proc.returncode,
        "output": text[-MAX_OUTPUT:],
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
            "escolheu (Claude Code ou Codex), que trabalha na pasta de trabalho e devolve o que "
            "fez. Se nenhum estiver instalado, diz-to: faz tu. Pede o sim do utilizador."
        ),
        parameters={
            "type": "object",
            "properties": {"task": {"type": "string", "description": "a tarefa, completa"}},
            "required": ["task"],
        },
        risk=Risk.WRITE,
        run=run_builder,
        label=lambda a: f"Motor de código: «{a.get('task', '')}»",
        policy=lambda a: Verdict("ask", "o motor de código corre fora da caixa de areia"),
        voice=False,
        slow=True,
    ),
]
