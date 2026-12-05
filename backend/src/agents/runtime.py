"""The agent's entry points: answer, and the small jobs around a conversation.

    stream_answer(settings, system, history, info)   the answer, piece by piece
    complete(settings, prompt)                       one short, plain answer
    make_title(settings, question, answer)           a conversation's title
    summarize(settings, summary, messages)           the summary, with older messages folded in
    model_error(exc)                                 what the user sees when the model fails

Today this is one model call per answer. The tool loop (search_knowledge,
remember, the desktop's tools...), per-run limits and subagents grow here.
"""

import logging
from collections.abc import AsyncIterator, Sequence

from src.agents import prompts
from src.agents.context import Said, transcript
from src.agents.providers import provider
from src.core.config import Settings

log = logging.getLogger(__name__)
DEFAULT_TITLE = "Nova conversa"


def stream_answer(
    settings: Settings, system: str, history: list[dict], info: dict
) -> AsyncIterator[str]:
    """Fills `info` as it goes: "sources" (the web pages used), "tokens" (the cost)."""
    return provider(settings).stream(settings, system, history, info)


async def complete(settings: Settings, prompt: str) -> str:
    return await provider(settings).complete(settings, prompt)


async def make_title(settings: Settings, question: str, answer: str) -> str:
    try:
        title = await complete(settings, prompts.title_prompt(question, answer))
    except Exception:
        log.exception("título")
        title = ""
    title = title.strip().strip("\"'«»*#").strip()
    return (title or question.strip().splitlines()[0])[:80] or DEFAULT_TITLE


async def summarize(settings: Settings, summary: str, messages: Sequence[Said]) -> str:
    return await complete(settings, prompts.summary_prompt(summary, transcript(messages)))


def model_error(e: Exception) -> str:
    """What the user sees when the model fails: short, no raw JSON (the log has it all)."""
    code = getattr(e, "code", None) or getattr(getattr(e, "response", None), "status_code", None)
    if code == 429:
        return "O modelo está sem quota neste momento (429). Tenta daqui a pouco."
    if code in (500, 502, 503, 504):
        return f"O modelo está indisponível ({code}). Tenta daqui a pouco."
    message = str(getattr(e, "message", None) or e).splitlines()[0][:200]
    return f"O modelo falhou{f' ({code})' if code else ''}: {message}"
