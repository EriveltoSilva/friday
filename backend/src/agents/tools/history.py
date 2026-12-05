"""search_history: look in what was said before, beyond the summary."""

from src.agents.enums import Risk
from src.agents.tools import Tool, ToolContext
from src.chats.repositories import ChatRepository
from src.core.database import get_sessionmaker


async def search_history(ctx: ToolContext, args: dict) -> dict:
    query = str(args.get("query", ""))[:500]
    async with get_sessionmaker()() as db:
        found = await ChatRepository(db).search_messages(ctx.user_id, query)
    return {
        "results": [
            {
                "conversation": chat.title,
                "this_conversation": chat.id == ctx.chat_id,
                "date": m.created_at.date().isoformat(),
                "who": "utilizador" if m.role == "user" else "assistente",
                "text": m.content[:600],
            }
            for m, chat in found
        ]
    }


TOOLS = [
    Tool(
        name="search_history",
        description=(
            "Procura nas conversas anteriores do utilizador (nesta e nas outras), por "
            "palavras. Usa quando o resumo não chega ou quando o utilizador fala de algo "
            "que disse antes."
        ),
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string", "description": "palavras a procurar"}},
            "required": ["query"],
        },
        risk=Risk.READ,
        run=search_history,
        label=lambda args: f"Procurei no histórico: «{args.get('query', '')}»",
    )
]
