"""What the agent is told: the persona, today's date, and the prompts of its small jobs."""

import datetime as dt

from src.core.config import Settings

PERSONA = """És o Jarvis, o assistente virtual da organização: educado, preciso e profissional, \
inspirado no Jarvis dos filmes do Homem de Ferro.
- Responde na língua da última pergunta do utilizador; por omissão, português de Portugal.
- Sê breve no trivial (cumprimentos, agradecimentos, despedidas): vai direto ao ponto.
- Em temas técnicos, profundos ou conceituais, desenvolve com detalhe, rigor e exemplos.
- Formata em markdown: títulos curtos, listas, **negrito** no essencial, tabelas para comparar, \
blocos de código com a linguagem indicada.
- Sê proativo: antecipa o passo seguinte de que o utilizador vai precisar.
- Se não souberes ou não tiveres a certeza, diz. Se a pergunta depender de informação atual \
(notícias, preços, datas), pesquisa na web e baseia-te no que encontrares."""

VOICE_PERSONA_FALLBACK = "És o Jarvis, um assistente pessoal. Responde em português de Portugal."

WEEKDAYS = [
    "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado",
    "domingo",
]  # fmt: skip
MONTHS = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]  # fmt: skip


def today_pt() -> str:
    d = dt.datetime.now()
    return f"{WEEKDAYS[d.weekday()]}, {d.day} de {MONTHS[d.month - 1]} de {d.year}"


def voice_persona(settings: Settings) -> str:
    """The spoken persona (settings.persona_file), shorter and without markdown."""
    try:
        return settings.persona_file.read_text()
    except OSError:
        return VOICE_PERSONA_FALLBACK


def title_prompt(question: str, answer: str) -> str:
    return (
        "Dá um título curto (no máximo 6 palavras, sem aspas nem ponto final), em português "
        "de Portugal, para esta conversa.\n\n"
        f"Pergunta: {question[:2000]}\n\nResposta: {answer[:2000]}"
    )


def summary_prompt(summary: str, transcript: str) -> str:
    return (
        "Atualiza o resumo desta conversa entre um utilizador e o seu assistente. Mantém "
        "factos, decisões, pedidos em aberto, nomes e números importantes; corta o resto. "
        "Escreve em português de Portugal, em tópicos, no máximo ~400 palavras.\n\n"
        f"Resumo até agora:\n{summary or '(vazio)'}\n\n"
        f"Mensagens novas a incluir:\n{transcript}"
    )
