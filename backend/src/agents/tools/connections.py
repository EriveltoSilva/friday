"""The user's apps through MCP (src/connections): connect one (with their yes), see its
tools, read freely (read_connection: only tools marked read-only), act with their yes
(use_connection: always confirmed, never skippable), disconnect."""

from src.agents.enums import Risk
from src.agents.policy import Verdict
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker


async def _do(fn, *args) -> dict:
    from src.connections import services  # lazily: rule 3

    async with get_sessionmaker()() as db:
        try:
            return await getattr(services, fn)(db, *args)
        except services.ConnectionError_ as e:
            return {"error": str(e)}


async def add_connection(ctx: ToolContext, args: dict) -> dict:
    return await _do(
        "add", ctx.settings, ctx.user_id, str(args.get("name", "")), str(args.get("url", "")),
        str(args.get("key", "")),
    )  # fmt: skip


async def prepare_add(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    return args, f"Ligar «{args.get('name', '')}» ({args.get('url', '')})"


async def connection_tools(ctx: ToolContext, args: dict) -> dict:
    return await _do("tools_of", ctx.settings, ctx.user_id, str(args.get("name", "")))


def _call(read_only: bool):
    async def run(ctx: ToolContext, args: dict) -> dict:
        tool_args = args.get("args") if isinstance(args.get("args"), dict) else {}
        return await _do(
            "call", ctx.settings, ctx.user_id, str(args.get("name", "")),
            str(args.get("tool", "")), tool_args, read_only,
        )  # fmt: skip

    return run


async def prepare_use(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    return args, f"Em {args.get('name', '')}: {args.get('tool', '')}"


async def remove_connection(ctx: ToolContext, args: dict) -> dict:
    return await _do("remove", ctx.user_id, str(args.get("name", "")))


async def prepare_remove(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    return args, f"Desligar «{args.get('name', '')}»"


CALL = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "a ligação (p. ex. linear)"},
        "tool": {"type": "string", "description": "a ferramenta, de connection_tools"},
        "args": {"type": "object", "description": "os argumentos, como o esquema da ferramenta"},
    },
    "required": ["name", "tool"],
}

TOOLS = [
    Tool(
        name="add_connection",
        description=(
            "Liga uma app do utilizador através do seu servidor MCP (Linear, Notion, GitHub…), "
            "só quando ele pede. name: uma palavra (linear). url: o endereço https do servidor "
            "MCP. key: a chave ou token, se o utilizador a deu."
        ),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "url": {"type": "string"},
                "key": {"type": "string"},
            },
            "required": ["name", "url"],
        },
        risk=Risk.IRREVERSIBLE,
        run=add_connection,
        label=lambda a: f"Ligar {a.get('name', '')}",
        prepare=prepare_add,
        voice=False,
    ),
    Tool(
        name="connection_tools",
        description="As ferramentas que uma ligação MCP oferece, com os argumentos e se só leem.",
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
        risk=Risk.READ,
        run=connection_tools,
        label=lambda a: f"A ver o que {a.get('name', '')} oferece",
    ),
    Tool(
        name="read_connection",
        description="Usa uma ferramenta de uma ligação MCP que só lê (read_only). Corre logo.",
        parameters=CALL,
        risk=Risk.READ,
        run=_call(read_only=True),
        label=lambda a: f"A ler em {a.get('name', '')} ({a.get('tool', '')})",
        slow=True,
    ),
    Tool(
        name="use_connection",
        description=(
            "Usa uma ferramenta de uma ligação MCP que faz alterações (criar, mudar, enviar). "
            "Pede sempre o sim do utilizador."
        ),
        parameters=CALL,
        risk=Risk.WRITE,
        run=_call(read_only=False),
        label=lambda a: f"Em {a.get('name', '')}: {a.get('tool', '')}",
        prepare=prepare_use,
        policy=lambda a: Verdict("ask", "agir numa app precisa do teu sim", unskippable=True),
        voice=False,
    ),
    Tool(
        name="remove_connection",
        description="Desliga uma ligação MCP (a chave é apagada).",
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
        risk=Risk.IRREVERSIBLE,
        run=remove_connection,
        label=lambda a: f"Desligar {a.get('name', '')}",
        prepare=prepare_remove,
        voice=False,
    ),
]
