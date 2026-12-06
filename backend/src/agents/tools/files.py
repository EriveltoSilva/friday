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


PATH = {
    "type": "string",
    "description": "caminho relativo à pasta de trabalho, p. ex. site/index.html",
}

TOOLS = [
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
        description="Lê um ficheiro de texto da pasta de trabalho.",
        parameters={"type": "object", "properties": {"path": PATH}, "required": ["path"]},
        risk=Risk.READ,
        run=read_file,
        label=lambda a: f"A ler {a.get('path', '')}",
    ),
    Tool(
        name="search_files",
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
        voice=False,
        max_args=1_000_000,  # a whole page, CSS and JS inside (the quota still counts)
    ),
]
