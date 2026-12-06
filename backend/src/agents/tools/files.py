"""The agent's files on the server: the conversation's (or project's, or agent's) folder
(agents/workspace.py). Reading is free; writing is reversible and shown to the user."""

from src.agents import workspace
from src.agents.enums import Risk
from src.agents.tools import Tool, ToolContext


def _folder(ctx: ToolContext):
    return workspace.area_dir(ctx.settings, ctx.user_id, ctx.workspace())


def _safe(fn):
    async def run(ctx: ToolContext, args: dict) -> dict:
        try:
            return fn(ctx, args)
        except workspace.WorkspaceError as e:
            return {"error": str(e)}

    return run


@_safe
def list_files(ctx: ToolContext, args: dict) -> dict:
    return {"files": workspace.list_files(_folder(ctx), str(args.get("folder", "")))}


@_safe
def read_file(ctx: ToolContext, args: dict) -> dict:
    return workspace.read_file(_folder(ctx), str(args.get("path", "")))


@_safe
def search_files(ctx: ToolContext, args: dict) -> dict:
    return {"hits": workspace.search_files(_folder(ctx), str(args.get("query", "")))}


@_safe
def write_file(ctx: ToolContext, args: dict) -> dict:
    content = args.get("content")
    if not isinstance(content, str):
        return {"error": "falta o conteúdo (texto)"}
    path, append = str(args.get("path", "")), args.get("append") is True
    return workspace.write_file(ctx.settings, ctx.user_id, _folder(ctx), path, content, append)


async def _where(ctx: ToolContext, area: str) -> str:
    """The area in words: «the conversation X», «the agent Y», «the project Z»."""
    import uuid

    from src.chats.models import Chat
    from src.core.database import get_sessionmaker
    from src.jobs.models import BackgroundAgent
    from src.projects.models import Project

    kind, ref = area.split("/")
    model, what, field = {
        "chats": (Chat, "a conversa", "title"),
        "agents": (BackgroundAgent, "o agente", "title"),
        "projects": (Project, "o projeto", "name"),
    }[kind]
    async with get_sessionmaker()() as db:
        row = await db.get(model, uuid.UUID(ref))
    return f"{what} «{getattr(row, field)}»" if row and row.user_id == ctx.user_id else what


async def open_file(ctx: ToolContext, args: dict) -> dict:
    """Find one of the user's files, in any conversation, project or agent, and show it:
    the client (the desktop's stage, the web) opens what comes in `show`."""
    query = str(args.get("name", "")).strip()
    found = workspace.find(ctx.settings, ctx.user_id, query)
    if not found:
        return {"error": f"não encontrei nenhum ficheiro teu com «{query}»"}
    best = found[0]
    show = {
        "area": best["area"],
        "path": best["path"],
        "name": best["name"],
        "page": best["name"].lower().endswith((".html", ".htm")),
    }
    out = {
        "opened": best["name"],
        "from": await _where(ctx, best["area"]),
        "show": show,
        "_como": "já está aberto no ecrã do utilizador: diz-lhe numa frase o que abriste",
    }
    if others := [f"{f['name']} ({f['path']})" for f in found[1:]]:
        out["also_found"] = others  # if it was not this one, open another by its path
    return out


PATH = {
    "type": "string",
    "description": "caminho relativo à pasta de trabalho, p. ex. site/index.html",
}

TOOLS = [
    Tool(
        name="open_file",
        description=(
            "Abre no ecrã do utilizador um ficheiro dele que está no servidor (uma página "
            "web, um relatório, um documento), feito nesta ou em qualquer conversa, projeto "
            "ou agente passado. Procura pelo nome ou por palavras (ex.: «data engineering», "
            "«relatorio.html»). Usa quando ele pede para abrir, mostrar ou ver um ficheiro. "
            "Ficheiros do PC dele abrem-se com open_path."
        ),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "o nome ou palavras do ficheiro"}
            },
            "required": ["name"],
        },
        risk=Risk.READ,
        run=open_file,
        label=lambda args: f"Abri «{str(args.get('name', ''))[:80]}»",
    ),
    Tool(
        name="list_files",
        description="Lista os ficheiros da tua pasta de trabalho (desta conversa ou projeto).",
        parameters={"type": "object", "properties": {"folder": PATH}},
        risk=Risk.READ,
        run=list_files,
        label=lambda a: "A ver os ficheiros de trabalho",
    ),
    Tool(
        name="read_file",
        external=True,
        description="Lê um ficheiro de texto da pasta de trabalho.",
        parameters={"type": "object", "properties": {"path": PATH}, "required": ["path"]},
        risk=Risk.READ,
        run=read_file,
        label=lambda a: f"A ler {a.get('path', '')}",
    ),
    Tool(
        name="search_files",
        external=True,
        description="Procura texto nos ficheiros da pasta de trabalho (nomes e conteúdo).",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        risk=Risk.READ,
        run=search_files,
        label=lambda a: f"A procurar «{a.get('query', '')}» nos ficheiros",
    ),
    Tool(
        name="write_file",
        description=(
            "Escreve (cria ou substitui) um ficheiro de texto na pasta de trabalho: documentos "
            "em markdown, páginas web, código, CSV. O utilizador vê-o e pode descarregá-lo. "
            "Um ficheiro grande (uma página completa) vai inteiro numa chamada; se não couber "
            "na tua resposta, escreve o início e acrescenta o resto com append true, no mesmo "
            "ficheiro, por ordem (nunca em ficheiros separados para juntar depois)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": PATH,
                "content": {"type": "string"},
                "append": {"type": "boolean", "description": "acrescentar ao fim do ficheiro"},
            },
            "required": ["path", "content"],
        },
        risk=Risk.WRITE,
        run=write_file,
        label=lambda a: f"Escrevi {a.get('path', '')}",
        max_args=1_000_000,  # a whole page, CSS and JS inside (the quota still counts)
    ),
]
