"""remember and forget: the user asks the agent to keep or drop a fact about them."""

import uuid

from src.agents.enums import Risk
from src.agents.memory import save_fact
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker, utcnow
from src.memories.enums import MemoryCategory
from src.memories.repositories import MemoryRepository


async def remember(ctx: ToolContext, args: dict) -> dict:
    async with get_sessionmaker()() as db:
        memory = await save_fact(
            db,
            ctx.settings,
            ctx.user_id,
            str(args.get("fact", "")),
            str(args.get("category", MemoryCategory.OTHER)),
        )
        if memory is None:
            return {"error": "não guardei: está vazio ou tem dados sensíveis (números de conta...)"}
        await db.commit()
        return {"saved": memory.content}


async def _find(ctx: ToolContext, args: dict):
    async with get_sessionmaker()() as db:
        found = await MemoryRepository(db).search(ctx.user_id, str(args.get("fact", "")), limit=1)
    return found[0] if found else None


async def prepare_forget(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    """Which fact exactly: that is what the user confirms, and what is then deleted."""
    memory = await _find(ctx, args)
    if not memory:
        return {**args, "memory_id": None}, f"Esquecer «{args.get('fact', '')}» (não encontrei)"
    return {**args, "memory_id": str(memory.id)}, f"Esquecer: «{memory.content}»"


async def forget(ctx: ToolContext, args: dict) -> dict:
    if not args.get("memory_id"):
        return {"error": "não encontrei esse facto na memória"}
    async with get_sessionmaker()() as db:
        repo = MemoryRepository(db)
        memory = await repo.get_owned(uuid.UUID(args["memory_id"]), ctx.user_id)
        if not memory:
            return {"error": "esse facto já não existe"}
        memory.deleted_at = utcnow()
        await db.commit()
        return {"forgotten": memory.content}


TOOLS = [
    Tool(
        name="remember",
        description=(
            "Guarda um facto duradouro sobre o utilizador, quando ele pede para te lembrares "
            "(preferências, função, projetos, pessoas com quem trabalha). Nunca dados sensíveis."
        ),
        parameters={
            "type": "object",
            "properties": {
                "fact": {"type": "string", "description": "o facto, curto, na 3.ª pessoa"},
                "category": {
                    "type": "string",
                    "enum": [c.value for c in MemoryCategory],
                    "description": "o tipo de facto",
                },
            },
            "required": ["fact"],
        },
        risk=Risk.WRITE,
        run=remember,
        label=lambda args: f"Guardei na memória: «{args.get('fact', '')}»",
    ),
    Tool(
        name="forget",
        description=(
            "Apaga um facto da memória sobre o utilizador, quando ele pede para esqueceres."
        ),
        parameters={
            "type": "object",
            "properties": {"fact": {"type": "string", "description": "o facto a esquecer"}},
            "required": ["fact"],
        },
        risk=Risk.IRREVERSIBLE,
        run=forget,
        prepare=prepare_forget,
        voice=False,
        label=lambda args: f"Esqueci: «{args.get('fact', '')}»",
    ),
]
