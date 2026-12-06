"""plan_steps: before a long request, the agent shows its plan (the progress card)."""

from src.agents.enums import Risk
from src.agents.tools import Tool, ToolContext

MAX_STEPS = 12


async def plan_steps(ctx: ToolContext, args: dict) -> dict:
    steps = [str(s).strip()[:160] for s in (args.get("steps") or []) if str(s).strip()]
    if not steps:
        return {"error": "o plano não tem passos"}
    return {"plan": steps[:MAX_STEPS], "note": "mostrado ao utilizador; segue-o"}


TOOLS = [
    Tool(
        name="plan_steps",
        description=(
            "Antes de um pedido com vários passos, mostra ao utilizador o plano: passos curtos, "
            "pela ordem. Depois segue-o."
        ),
        parameters={
            "type": "object",
            "properties": {"steps": {"type": "array", "items": {"type": "string"}}},
            "required": ["steps"],
        },
        risk=Risk.READ,
        run=plan_steps,
        voice=False,
        label=lambda a: (
            "Plano: " + " → ".join(str(s)[:40] for s in (a.get("steps") or [])[:MAX_STEPS])
        ),
    ),
]
