"""The crew: the kinds of background agent, each with its role, its tools, its kind of
work (which picks its model) and its effort (its limits).

    member(kind)                          the member, or None
    choose(settings, prefs, kind, model)  (model, effort) for one agent

The model: the user's choice for that member, else the administrator's (settings.crew_models,
by member or by kind of work), else the conversation's; then limits.pick (J1: the next free
model when that one is out). Effort: the user's, else the member's.
"""

from dataclasses import dataclass

from src.agents import limits
from src.agents.providers import resolve_model
from src.core.config import Settings
from src.identity.schemas import SettingsResponse

FILES = ("list_files", "read_file", "search_files", "write_file")
READ_FILES = ("list_files", "read_file", "search_files")
WEB = ("web_search", "web_fetch")


@dataclass(frozen=True)
class Member:
    kind: str
    name: str  # as the user sees it
    role: str  # what it does: in its prompt and in send_agent's description
    work: str  # chat | code | research | pc
    tools: tuple[str, ...]
    effort: str = "medium"


CREW = {
    m.kind: m
    for m in [
        Member(
            "scout", "pesquisa",
            "procura e lê na web, nas conversas e nas ligações do utilizador; deixa um resumo "
            "com as fontes", "research",
            (*WEB, *FILES, "search_history", "connection_tools", "read_connection", "use_skill",
             "plan_steps"),
        ),
        Member(
            "builder", "construtor",
            "faz páginas web, documentos e programas na sua pasta: escreve, corre na caixa de "
            "areia, corrige até funcionar", "code",
            (*FILES, "run_command", "check_page", "run_builder", *WEB, "use_skill", "plan_steps"),
            "high",
        ),
        Member(
            "writer", "escritor",
            "escreve textos: relatórios, emails, resumos, propostas (em markdown, na sua pasta)",
            "chat", (*FILES, *WEB, "search_history", "use_skill", "plan_steps"),
        ),
        Member(
            "reviewer", "revisor",
            "verifica o trabalho de outro agente: lê os ficheiros, corre-os, aponta o que falha "
            "e corrige só o que é pequeno", "code",
            (*FILES, "run_command", "check_page", "web_fetch", "plan_steps"), "low",
        ),
        Member(
            "tidier", "arrumador",
            "organiza ficheiros e notas: junta, renomeia, resume, faz índices", "chat",
            (*FILES, "run_command", "plan_steps"), "low",
        ),
        Member(
            "operator", "operador do PC",
            "trabalha no PC emparelhado do utilizador (janelas, ficheiros nas pastas "
            "autorizadas), com as mesmas regras e o sim dele", "pc",
            ("pc_windows", "pc_look", "pc_act", "pc_guide", "pc_files", "pc_open",
             "pc_screenshot", "pc_file", "plan_steps", *READ_FILES),
        ),
    ]
}  # fmt: skip

# effort -> (steps, seconds, tokens), never above the server's limits
EFFORT = {"low": (15, 300, 150_000), "medium": (40, 900, 400_000), "high": (80, 1800, 800_000)}


def member(kind: str) -> Member | None:
    return CREW.get(kind)


def limits_of(settings: Settings, effort: str) -> Settings:
    steps, seconds, tokens = EFFORT.get(effort, EFFORT["medium"])
    return settings.model_copy(
        update={
            "agent_max_steps": min(steps, settings.background_max_steps),
            "agent_max_seconds": min(seconds, settings.background_max_seconds),
            "agent_max_tokens": min(tokens, settings.background_max_tokens),
        }
    )


async def choose(
    settings: Settings, prefs: SettingsResponse, kind: str, chat_model: str | None
) -> tuple[str, str]:
    m = CREW[kind]
    mine = prefs.crew.get(kind)
    wanted = (
        (mine and mine.model)
        or settings.crew_models.get(kind)
        or settings.crew_models.get(m.work)
        or chat_model
    )
    model = resolve_model(settings, wanted)
    return await limits.pick(settings, model), (mine and mine.effort) or m.effort
