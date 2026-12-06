"""run_command: a shell command in the sandbox (agents/sandbox.py), on the work folder.
Commands that delete, overwrite or install ask the user first; dangerous ones never run."""

from src.agents import sandbox, workspace
from src.agents.enums import Risk
from src.agents.policy import Verdict
from src.agents.tools import Tool, ToolContext


def command_policy(args: dict) -> Verdict | None:
    level, why = sandbox.classify(str(args.get("command", "")))
    if level == "block":
        return Verdict("block", why)
    if level == "ask":
        return Verdict("ask", f"este comando {why}: precisa do teu sim")
    return None


async def run_command(ctx: ToolContext, args: dict) -> dict:
    command = str(args.get("command", ""))
    level, why = sandbox.classify(command)
    if level == "block" or (level == "ask" and not ctx.confirmed):
        return {"error": f"não corri: {why}"}
    folder = workspace.area_dir(ctx.settings, ctx.user_id, ctx.workspace())
    return await sandbox.run(ctx.settings, folder, command)


async def prepare(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    return args, f"Correr «{str(args.get('command', ''))[:200]}» na caixa de areia"


TOOLS = [
    Tool(
        name="run_command",
        description=(
            "Corre um comando de shell numa caixa de areia isolada (Linux, Python 3, sem rede), "
            "na pasta de trabalho (/work): correr scripts, testes, converter ficheiros. Os "
            "ficheiros que criar ficam na pasta de trabalho. Para escrever um ficheiro usa "
            "write_file, nunca cat >, echo > ou heredocs (esses pedem o sim do utilizador)."
        ),
        parameters={
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
        risk=Risk.WRITE,
        run=run_command,
        label=lambda a: f"Correr «{str(a.get('command', ''))[:80]}»",
        prepare=prepare,
        policy=command_policy,
        voice=False,
        slow=True,
    ),
]
