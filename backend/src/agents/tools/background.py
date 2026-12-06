"""Background agents (src/jobs): send one off, ask how it goes, tell it something, stop it,
give it the yes it waits for. The work runs on the server's worker, never in the answer."""

from src.agents.enums import Risk
from src.agents.policy import Verdict
from src.agents.tools import Tool, ToolContext
from src.core.database import get_sessionmaker

KINDS = ["scout", "builder", "writer", "tidier", "operator"]


async def _do(fn: str, *args) -> dict:
    from src.jobs import services  # lazily: rule 3

    async with get_sessionmaker()() as db:
        try:
            return await getattr(services, fn)(db, *args)
        except services.JobError as e:
            return {"error": str(e)}


async def send_agent(ctx: ToolContext, args: dict) -> dict:
    if ctx.agent_id:
        return {"error": "um agente não manda outros agentes"}
    return await _do("send", ctx.settings, ctx.user_id, ctx.chat_id, args)


async def list_agents(ctx: ToolContext, args: dict) -> dict:
    return await _do("mine", ctx.user_id)


async def agent_report(ctx: ToolContext, args: dict) -> dict:
    return await _do("report", ctx.user_id, str(args.get("agent", "")))


async def tell_agent(ctx: ToolContext, args: dict) -> dict:
    return await _do("tell", ctx.user_id, str(args.get("agent", "")), str(args.get("message", "")))


async def stop_agent(ctx: ToolContext, args: dict) -> dict:
    return await _do("stop", ctx.user_id, str(args.get("agent", "")))


async def answer_agent(ctx: ToolContext, args: dict) -> dict:
    approve = args.get("approve") is True
    if approve and not ctx.confirmed:  # the yes is the user's, on the card
        return {"error": "o sim a um agente precisa da confirmação do utilizador"}
    return await _do("answer", ctx.user_id, str(args.get("agent", "")), approve)


async def prepare_answer(ctx: ToolContext, args: dict) -> tuple[dict, str]:
    found = await _do("report", ctx.user_id, str(args.get("agent", "")))
    waiting = found.get("waiting_for") or "a ação que pediu"
    return args, f"Dizer sim ao agente «{found.get('title', args.get('agent', ''))}»: {waiting}"


def _answer_policy(args: dict):
    if args.get("approve") is True:
        return Verdict("ask", "o sim a um agente é do utilizador", unskippable=True)
    return None


AGENT = {"type": "string", "description": "o agente: o código (8 caracteres) ou o título"}

TOOLS = [
    Tool(
        name="send_agent",
        description=(
            "Entrega um trabalho longo a um agente em segundo plano, que corre no servidor "
            "enquanto a conversa continua; a notícia chega à conversa quando ele acabar. "
            "type: scout (pesquisa na web e nas ligações), builder (páginas, documentos, "
            "programas: escreve e corre), writer (textos longos), tidier (arruma ficheiros), "
            "operator (trabalha no PC do utilizador). O agente não vê a conversa: brief diz "
            "tudo o que precisa; as palavras do utilizador vão sozinhas. inputs: o que já se "
            "sabe; returns: o que entregar. review: um revisor verifica antes de entregar "
            "(por omissão, só o trabalho do builder)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": KINDS},
                "title": {"type": "string", "description": "curto: «Página sobre crédito»"},
                "brief": {"type": "string"},
                "inputs": {"type": "string"},
                "returns": {"type": "string"},
                "review": {"type": "boolean"},
            },
            "required": ["type", "title", "brief"],
        },
        risk=Risk.WRITE,
        run=send_agent,
        label=lambda a: f"Agente «{a.get('title', '')}» a trabalhar em segundo plano",
        # sending one is safe ("send" is no action verb here): each of its actions is checked
        policy=lambda a: Verdict("safe"),
    ),
    Tool(
        name="list_agents",
        budget=6,  # asked again and again while waiting: a few looks are enough
        description="Os agentes em segundo plano do utilizador: estado e progresso.",
        parameters={"type": "object", "properties": {}},
        risk=Risk.READ,
        run=list_agents,
        label=lambda a: "A ver os agentes",
    ),
    Tool(
        name="agent_report",
        external=True,
        budget=6,  # asked again and again while waiting: a few looks are enough
        description="O relatório e os ficheiros de um agente (ou como vai, se ainda trabalha).",
        parameters={"type": "object", "properties": {"agent": AGENT}, "required": ["agent"]},
        risk=Risk.READ,
        run=agent_report,
        label=lambda a: "A ler o relatório do agente",
    ),
    Tool(
        name="tell_agent",
        description=(
            "Diz algo a um agente: uma correção ou mais informação. Se ainda trabalha, lê antes "
            "do próximo passo; se já acabou, continua a partir do relatório com isso."
        ),
        parameters={
            "type": "object",
            "properties": {"agent": AGENT, "message": {"type": "string"}},
            "required": ["agent", "message"],
        },
        risk=Risk.WRITE,
        run=tell_agent,
        label=lambda a: "Recado para o agente",
    ),
    Tool(
        name="stop_agent",
        description="Para um agente em segundo plano.",
        parameters={"type": "object", "properties": {"agent": AGENT}, "required": ["agent"]},
        risk=Risk.WRITE,
        run=stop_agent,
        label=lambda a: "A parar o agente",
    ),
    Tool(
        name="answer_agent",
        description=(
            "Responde ao agente que espera o sim do utilizador para uma ação: approve true "
            "(o utilizador confirma no cartão) ou false (não se faz e o agente continua)."
        ),
        parameters={
            "type": "object",
            "properties": {"agent": AGENT, "approve": {"type": "boolean"}},
            "required": ["agent", "approve"],
        },
        risk=Risk.WRITE,
        run=answer_agent,
        label=lambda a: "Sim ao agente" if a.get("approve") else "Não ao agente",
        prepare=prepare_answer,
        policy=_answer_policy,
    ),
]
