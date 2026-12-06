"""The agent's entry points: answer, and the small jobs around a conversation.

    stream_answer(settings, model, system, history, info, tools)   one model call, streamed
    complete(settings, prompt)                       one short, plain answer
    embed(settings, text)                            a vector for memory search (or None)
    make_title(settings, question, answer)           a conversation's title
    summarize(settings, summary, messages)           the summary, with older messages folded in

The loop that calls tools around these is in loop.py.
"""

import logging
import time
from collections.abc import AsyncIterator, Sequence

from src.agents import prompts, usage
from src.agents.context import Said, transcript
from src.agents.providers import gemini, model_name, provider
from src.core.config import Settings

log = logging.getLogger(__name__)
DEFAULT_TITLE = "Nova conversa"


def stream_answer(
    settings: Settings,
    model: str,
    system: str,
    history: list[dict],
    info: dict,
    tools: list[dict] | None = None,
) -> AsyncIterator[str]:
    """Fills `info` as it goes: "sources", "tokens", "tool_calls" (providers/__init__.py)."""
    return provider(settings, model).stream(settings, model, system, history, info, tools)


async def complete(settings: Settings, prompt: str) -> str:
    """A small job (a title, a memory pass, a summary) on the default model, recorded."""
    info: dict = {}
    called, ok = time.monotonic(), False
    try:
        answer = await provider(settings).complete(settings, prompt, info)
        ok = True
        return answer
    finally:
        ms = round((time.monotonic() - called) * 1000)
        await usage.record(settings, model_name(settings), info, ms, kind="small", ok=ok)


async def embed(settings: Settings, text: str) -> list[float] | None:
    """Gemini embeddings; None without GEMINI_API_KEY or when it fails (text search then)."""
    if not settings.gemini_api_key:
        return None
    try:
        return (await gemini.embed(settings, [text]))[0]
    except Exception:
        log.exception("embedding")
        return None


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
