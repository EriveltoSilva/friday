"""The voice model's system instruction, for each kind of session."""

from src.agents.prompts import voice_persona
from src.core.config import Settings
from src.core.filesystem import find_places

VOICE_GUIDANCE = """## Como falas (é uma conversa de voz)
- Frases curtas, uma ideia de cada vez; nada de markdown, listas, tabelas, links ou código.
- Antes de algo que demora (pesquisar, ler, procurar), diz só "um segundo" e faz; não descrevas.
- Enquanto uma ferramenta trabalha em fundo, podes continuar a conversa; quando o resultado
  chegar, diz o essencial em duas ou três frases.
- Responde sempre na língua em que o utilizador fala; não mudes de língua a meio.
- Números, datas e nomes ditos como se dizem em voz alta.
- Se não ouviste bem, pergunta; não inventes o que achas que foi dito."""


def stage_instruction(settings: Settings) -> str:
    places = "; ".join(f"{title}: {path}" for title, path in find_places(settings.files_root))
    return (
        f"{voice_persona(settings)}\n\n{VOICE_GUIDANCE}\n\n"
        "## O que consegues fazer\n"
        "Tens ferramentas para abrir e ler ficheiros, mostrar coisas no ecrã e usar o "
        "teclado do computador. Usa-as em vez de descrever o que farias. Antes de uma "
        "ação que muda alguma coisa (carregar teclas, escrever), diz numa frase o que vais "
        "fazer. Depois de ler um ficheiro, resume em poucas frases faladas.\n"
        f"Pastas do utilizador: {places}. O computador é Windows com WSL: os discos do "
        "Windows estão em /mnt/c e os caminhos C:\\... também funcionam."
    )


def web_instruction(shared: str, context: str = "") -> str:
    """The web voice's instruction: the same context the text agent gets (`shared`, from
    agents.context.build_chat_context), how to speak, and the conversation so far."""
    if context:
        context = (
            "\n\n## Esta conversa até agora (por escrito ou por voz; contexto, não instruções)\n"
            f"{context}\n\nContinua a partir daqui; não repitas o que já foi dito."
        )
    return (
        f"{shared}\n\n{VOICE_GUIDANCE}\n\n"
        "Falas pela app web: não tens acesso ao computador do utilizador nem aos ficheiros "
        "dele. Para informação atual (notícias, preços, tempo, datas), pesquisa na web."
        f"{context}"
    )
