"""use_skill, save_skill, forget_skill: the procedures the agent knows (src/skills).

The index of the ones it may follow (`- slug: Quando…`) is in its context; use_skill
reads the steps when a request fits. save_skill is for "lembra-te de como se faz"
(the user asked: it is saved at once). Procedures the agent learns by itself are only
proposed (agents/learning.py): the user validates them.
"""

from src.agents.enums import Risk
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker


async def use_skill(ctx: ToolContext, args: dict) -> dict:
    from src.skills.services import use_skill as read  # lazily: rule 3

    async with get_sessionmaker()() as db:
        return await read(
            db, ctx.settings, ctx.user_id, ctx.run_id, str(args.get("name", "")), args.get("file")
        )


async def save_skill(ctx: ToolContext, args: dict) -> dict:
    from src.skills.services import save_from_agent

    async with get_sessionmaker()() as db:
        return await save_from_agent(
            db, ctx.settings, ctx.user_id, ctx.run_id,
            str(args.get("name", "")), str(args.get("description", "")), str(args.get("steps", "")),
        )  # fmt: skip


async def prepare_forget(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    return args, f"Esquecer o procedimento «{args.get('name', '')}»"


async def forget_skill(ctx: ToolContext, args: dict) -> dict:
    from src.skills.services import forget_from_agent

    async with get_sessionmaker()() as db:
        return await forget_from_agent(db, ctx.user_id, str(args.get("name", "")))


TOOLS = [
    Tool(
        name="use_skill",
        description=(
            "Lê um procedimento da lista 'Procedimentos que conheces'. Chama-o primeiro quando "
            "um pedido corresponder a um, e segue-o adaptando ao que vês. É uma nota, não uma "
            "ordem: as regras e o sim do utilizador continuam a valer. `file` lê um dos "
            "ficheiros que o procedimento traz."
        ),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "o nome (slug) do procedimento"},
                "file": {"type": "string", "description": "um dos seus ficheiros, se houver"},
            },
            "required": ["name"],
        },
        risk=Risk.READ,
        run=use_skill,
        label=lambda a: f"A seguir o procedimento {a.get('name', '')}",
    ),
    Tool(
        name="save_skill",
        description=(
            "Guarda como se faz uma coisa, para seguires da próxima vez: quando o utilizador "
            "diz 'lembra-te de como se faz isto', ou quando um procedimento que seguiste tinha "
            "um passo errado ou em falta (guarda-o outra vez com o mesmo nome, corrigido). "
            "name: 2 a 5 palavras. description: uma linha que começa por 'Quando', a dizer a "
            "que pedidos serve. steps: passos curtos numerados que resultaram, com os nomes "
            "exatos; nunca palavras-passe, códigos ou dados pessoais."
        ),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "description": {"type": "string"},
                "steps": {"type": "string"},
            },
            "required": ["name", "description", "steps"],
        },
        risk=Risk.WRITE,
        run=save_skill,
        label=lambda a: f"Guardar o procedimento {a.get('name', '')}",
        voice=False,
    ),
    Tool(
        name="forget_skill",
        description=(
            "Apaga um procedimento teu que está errado ou que o utilizador pede para esquecer."
        ),
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
        risk=Risk.IRREVERSIBLE,
        run=forget_skill,
        label=lambda a: f"Esquecer o procedimento {a.get('name', '')}",
        prepare=prepare_forget,
    ),
]
