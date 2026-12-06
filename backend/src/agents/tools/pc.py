"""The user's PC, through the BAIO app paired with it (src/devices): see its windows, read
one (its controls, numbered), act in it with a short plan, show the user where to click,
and handle files in the folders the user authorized.

    pc_windows   read          the open windows
    pc_look      read          one window's controls (passwords never come with a value)
    pc_act       write         a plan of <= 40 steps; risky clicks ask first (unskippable)
    pc_guide     read          rings, arrows and numbered steps drawn on the screen
    pc_file      irreversible  write / move / delete inside the authorized folders

Safety is checked twice: here before anything is sent (devices/safety.py: apps never
touched, risky words, the plan's shape) and on the PC before every step, with the
window under each click (desktop/electron/device/helper.cs). A risky click runs only
with `confirmed`, which only the user's yes sets (ToolContext.confirmed).
"""

import base64
import re
import time

from src.agents.enums import Risk
from src.agents.policy import Verdict
from src.agents.tools import Tool, ToolContext
from src.devices import safety

OFFLINE = {
    "error": "o PC não está ligado: abre a app do BAIO no PC (e emparelha-o, se for a 1.ª vez)"
}
FILE_ACTIONS = ("write", "move", "delete")
MAX_CONTENT = 100_000


async def _ask(ctx: ToolContext, cmd: str, args: dict, timeout: float) -> dict:
    from src.devices import hub  # lazily: it holds the connections of this process

    try:
        answer = await hub.ask(ctx.user_id, cmd, args, timeout)
    except hub.Offline:
        return OFFLINE
    answer.pop("id", None)
    if answer.pop("ok", True) is False:
        return {"error": answer.get("error") or "o PC não conseguiu", **answer}
    return answer


def _refused(window: str, ctx: ToolContext) -> dict | None:
    app = safety.hands_off(window, ctx.settings.hands_off_extra)
    if app:
        return {"error": f"não mexo em {app}: é uma das aplicações em que nunca toco"}
    return None


async def pc_windows(ctx: ToolContext, args: dict) -> dict:
    answer = await _ask(ctx, "windows", {}, 15)
    for w in answer.get("windows", []):
        if isinstance(w, dict):
            app = safety.hands_off(str(w.get("app", "")), ctx.settings.hands_off_extra)
            app = app or safety.hands_off(str(w.get("title", "")), ctx.settings.hands_off_extra)
            if app:
                w["hands_off"] = True  # listed, so the model can say it won't touch it
    return answer


async def pc_look(ctx: ToolContext, args: dict) -> dict:
    window = str(args.get("window", ""))
    return _refused(window, ctx) or await _ask(
        ctx, "ui", {"window": window, "extra": ctx.settings.hands_off_extra}, 30
    )


def act_policy(args: dict) -> Verdict | None:
    steps = args.get("steps")
    if why := safety.check_plan(steps):
        return Verdict("block", why)
    if app := safety.hands_off(str(args.get("window", ""))):
        return Verdict("block", f"não mexo em {app}")
    if words := safety.risky_steps(steps):
        return Verdict("ask", f"clicar em «{words[0]}» precisa do teu sim", unskippable=True)
    return None


async def prepare_act(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    words = safety.risky_steps(args.get("steps", []))
    return args, f"Em «{args.get('window', '')}», carregar em «{'», «'.join(words)}»"


async def pc_act(ctx: ToolContext, args: dict) -> dict:
    window = str(args.get("window", ""))
    if refused := _refused(window, ctx):
        return refused
    plan = {
        "window": window,
        "steps": args.get("steps", []),
        "confirmed": ctx.confirmed,
        "extra": ctx.settings.hands_off_extra,
    }
    return await _ask(ctx, "act", plan, 180)


async def pc_guide(ctx: ToolContext, args: dict) -> dict:
    window = str(args.get("window", ""))
    marks = args.get("marks")
    if not isinstance(marks, list) or not 1 <= len(marks) <= 12:
        return {"error": "entre 1 e 12 marcas"}
    return await _ask(ctx, "guide", {"window": window, "marks": marks}, 120)


def _norm(path: str) -> str:
    return path.strip().replace("/", "\\").rstrip("\\").lower()


def inside(path: str, folders: list[str]) -> bool:
    """Is `path` inside one of the folders (Windows paths; the PC checks the real path)?"""
    p = _norm(path)
    if not re.match(r"^[a-z]:\\", p) or "\\..\\" in p + "\\" or "\\.\\" in p + "\\":
        return False
    return any(p.startswith(_norm(f) + "\\") for f in folders if f.strip())


async def _folders(ctx: ToolContext) -> list[str]:
    from src.core.database import get_sessionmaker
    from src.identity.services import user_settings  # lazily: rule 3

    async with get_sessionmaker()() as db:
        return (await user_settings(db, ctx.user_id)).pc_folders


def _file_label(args: dict) -> str:
    action, path = args.get("action"), args.get("path", "")
    if action == "move":
        return f"Mover {path} para {args.get('to', '')}"
    if action == "delete":
        return f"Apagar {path}"
    return f"Escrever {path}"


async def prepare_file(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    return args, _file_label(args) + " (no teu PC)"


async def pc_file(ctx: ToolContext, args: dict) -> dict:
    action = args.get("action")
    if action not in FILE_ACTIONS:
        return {"error": "a ação é write, move ou delete"}
    folders = await _folders(ctx)
    if not folders:
        return {"error": "ainda não há pastas autorizadas: escolhe-as nas Definições do PC"}
    paths = [str(args.get("path", ""))] + ([str(args.get("to", ""))] if action == "move" else [])
    if not all(inside(p, folders) for p in paths):
        return {"error": "só mexo em ficheiros dentro das pastas autorizadas"}
    content = str(args.get("content", ""))
    if len(content) > MAX_CONTENT:
        return {"error": "o conteúdo é grande demais"}
    return await _ask(
        ctx,
        "file",
        {"action": action, "path": paths[0], "to": args.get("to"), "content": content,
         "folders": folders, "confirmed": ctx.confirmed},
        60,
    )  # fmt: skip


async def pc_files(ctx: ToolContext, args: dict) -> dict:
    folders = await _folders(ctx)
    if not folders:
        return {"error": "ainda não há pastas autorizadas: escolhe-as nas Definições do PC"}
    action = str(args.get("action", "list"))
    if action not in ("list", "read", "search"):
        return {"error": "a ação é list, read ou search"}
    path = str(args.get("path", "")) or folders[0]
    if not any(_norm(path) == _norm(f) for f in folders) and not inside(path, folders):
        return {"error": "só vejo ficheiros dentro das pastas autorizadas"}
    sent = {"action": action, "path": path, "query": str(args.get("query", "")), "folders": folders}
    return await _ask(ctx, "files", sent, 30)


async def pc_open(ctx: ToolContext, args: dict) -> dict:
    target = str(args.get("target", "")).strip()
    if re.match(r"^https?://", target, re.IGNORECASE):
        return await _ask(ctx, "open", {"target": target}, 15)
    folders = await _folders(ctx)
    if not inside(target, folders):
        return {"error": "só abro endereços web ou ficheiros das pastas autorizadas"}
    if re.search(r"\.(exe|bat|cmd|ps1|vbs|js|msi|lnk|scr|com|hta|reg)$", target, re.IGNORECASE):
        return {"error": "não abro programas nem scripts"}
    return await _ask(ctx, "open", {"target": target, "folders": folders}, 15)


async def pc_screenshot(ctx: ToolContext, args: dict) -> dict:
    from src.agents import workspace

    window = str(args.get("window", ""))
    if refused := _refused(window, ctx):
        return refused
    answer = await _ask(
        ctx, "capture", {"window": window, "extra": ctx.settings.hands_off_extra}, 30
    )
    png = answer.pop("png", None)
    if "error" in answer or not isinstance(png, str):
        return answer if "error" in answer else {"error": "o PC não mandou a imagem"}
    folder = workspace.area_dir(ctx.settings, ctx.user_id, ctx.workspace())
    name = workspace.save_bytes(
        folder, f"capturas/janela-{int(time.time())}.png", base64.b64decode(png)
    )
    return {
        **answer,
        "saved": name,
        "note": "guardada na pasta de trabalho; o utilizador pode vê-la",
    }


WINDOW = {"type": "string", "description": "a janela: o título (ou parte) ou a aplicação"}
STEP_HELP = (
    "Cada passo é um objeto com `do`: click_text {text} (um botão/ligação pelo texto), "
    "fill {target, value} (escreve num campo e relê), choose {target, option}, "
    "scroll {direction, amount}, set {target, value}, focus {target}, click {target} "
    "(o número do controlo dado por pc_look), type {text}, key {keys} (ex. 'ctrl+s'), "
    "click_at {x, y}, wait {ms}."
)

TOOLS = [
    Tool(
        name="pc_files",
        external=True,
        description=(
            "Vê ficheiros no PC do utilizador, só nas pastas que ele autorizou: action list "
            "(o que há numa pasta), read (o texto de um ficheiro) ou search (procurar pelo nome "
            "ou texto, com query). path: caminho completo do Windows."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "read", "search"]},
                "path": {"type": "string"},
                "query": {"type": "string"},
            },
            "required": ["action"],
        },
        risk=Risk.READ,
        run=pc_files,
        label=lambda a: f"A ver {a.get('path') or 'as pastas autorizadas'} no teu PC",
    ),
    Tool(
        name="pc_open",
        description=(
            "Abre no PC do utilizador um endereço web (no browser) ou um ficheiro das pastas "
            "autorizadas (no programa dele). Nunca programas nem scripts."
        ),
        parameters={
            "type": "object",
            "properties": {"target": {"type": "string"}},
            "required": ["target"],
        },
        risk=Risk.WRITE,
        run=pc_open,
        label=lambda a: f"Abri {a.get('target', '')} no teu PC",
    ),
    Tool(
        name="pc_screenshot",
        external=True,
        budget=6,  # asked again and again while waiting: a few looks are enough
        description=(
            "Tira uma captura de uma janela do PC (nunca das aplicações proibidas) e guarda-a na "
            "pasta de trabalho, para o utilizador ver; usa pc_look para ler o que a janela tem."
        ),
        parameters={"type": "object", "properties": {"window": WINDOW}, "required": ["window"]},
        risk=Risk.READ,
        run=pc_screenshot,
        label=lambda a: f"Captura de «{a.get('window', '')}»",
        slow=True,
    ),
    Tool(
        name="pc_windows",
        budget=6,  # asked again and again while waiting: a few looks are enough
        description=(
            "Lista as janelas abertas no PC do utilizador (nunca toco nas marcadas hands_off)."
        ),
        parameters={"type": "object", "properties": {}},
        risk=Risk.READ,
        run=pc_windows,
        label=lambda a: "A ver as janelas do teu PC",
    ),
    Tool(
        name="pc_look",
        external=True,
        budget=6,  # asked again and again while waiting: a few looks are enough
        description=(
            "Lê uma janela do PC: os controlos numerados (botões, campos, listas) com o texto "
            "que mostram. Chama-o antes de pc_act para saberes os nomes exatos."
        ),
        parameters={"type": "object", "properties": {"window": WINDOW}, "required": ["window"]},
        risk=Risk.READ,
        run=pc_look,
        label=lambda a: f"A ler a janela «{a.get('window', '')}»",
        slow=True,
    ),
    Tool(
        name="pc_act",
        description=(
            "Faz um plano curto (até 40 passos) numa janela do PC, como o utilizador faria. "
            + STEP_HELP
            + " O utilizador pode parar a qualquer momento (mexer no rato para). Carregar em "
            "botões que apagam, pagam, enviam ou assinam pede-lhe o sim primeiro."
        ),
        parameters={
            "type": "object",
            "properties": {
                "window": WINDOW,
                "steps": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["window", "steps"],
        },
        risk=Risk.WRITE,
        run=pc_act,
        label=lambda a: f"{len(a.get('steps') or [])} passos em «{a.get('window', '')}»",
        prepare=prepare_act,
        policy=act_policy,
        slow=True,
    ),
    Tool(
        name="pc_guide",
        description=(
            "Mostra ao utilizador onde carregar, sem fazer nada: anéis, setas e passos "
            "numerados desenhados por cima da janela. marks: [{target (número do controlo) "
            "ou text, label}] pela ordem a seguir."
        ),
        parameters={
            "type": "object",
            "properties": {
                "window": WINDOW,
                "marks": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["window", "marks"],
        },
        risk=Risk.READ,
        run=pc_guide,
        label=lambda a: f"A mostrar {len(a.get('marks') or [])} passos em «{a.get('window', '')}»",
    ),
    Tool(
        name="pc_file",
        external=True,
        description=(
            "Escreve, move ou apaga um ficheiro no PC do utilizador, só dentro das pastas que "
            "ele autorizou (caminhos completos do Windows). Pede sempre o sim."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(FILE_ACTIONS)},
                "path": {"type": "string"},
                "to": {"type": "string", "description": "para onde (move)"},
                "content": {"type": "string", "description": "o texto (write)"},
            },
            "required": ["action", "path"],
        },
        risk=Risk.IRREVERSIBLE,
        run=pc_file,
        label=_file_label,
        prepare=prepare_file,
        max_args=MAX_CONTENT + 2_000,  # the file's text, up to what the PC accepts
    ),
]
