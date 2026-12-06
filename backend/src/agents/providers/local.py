"""The bank's own model server (settings.local_llm_url), OpenAI-compatible: vLLM, LM Studio,
llama.cpp, SGLang, LiteLLM. Its models are offered as "local:<id>", read from its
`/models` (refresh) and kept for five minutes.
"""

import logging
import time
from collections.abc import AsyncIterator

from src.agents.providers import openai_compat
from src.core.config import Settings

log = logging.getLogger(__name__)
PREFIX = "local:"
TTL = 300
_cache: dict = {"url": "", "at": 0.0, "models": []}


def _key(settings: Settings) -> str:
    return settings.local_llm_key.get_secret_value() if settings.local_llm_key else ""


def models() -> list[str]:
    """The ids last read ("local:<id>"), without asking the server."""
    return [f"{PREFIX}{m}" for m in _cache["models"]]


async def refresh(settings: Settings) -> list[str]:
    """The server's models now (or the last ones read, when it does not answer)."""
    url = settings.local_llm_url
    if not url:
        _cache.update(url="", models=[])
        return []
    if _cache["url"] == url and time.monotonic() - _cache["at"] < TTL:
        return models()
    try:
        found = await openai_compat.list_models(url, _key(settings))
        _cache.update(url=url, at=time.monotonic(), models=found)
    except Exception:
        log.warning("o servidor de modelos do banco não respondeu (%s)", url)
        _cache.update(url=url, at=time.monotonic())
    return models()


def stream(
    settings: Settings,
    model: str,
    system: str,
    history: list[dict],
    info: dict,
    tools: list[dict] | None = None,
) -> AsyncIterator[str]:
    return openai_compat.stream_chat(
        settings.local_llm_url, _key(settings), model.removeprefix(PREFIX), system, history,
        info, tools,
    )  # fmt: skip


async def complete(settings: Settings, prompt: str, info: dict | None = None) -> str:
    model = (models() or [""])[0].removeprefix(PREFIX)
    return await openai_compat.complete_chat(
        settings.local_llm_url, _key(settings), model, prompt, info
    )
