"""DeepSeek: the OpenAI-style chat API (openai_compat.py). No web search; calls our tools.

The model reasons first (reasoning_content, not shown) and then writes the answer
(content) or asks for tools (tool_calls, which arrive in pieces).
"""

from collections.abc import AsyncIterator

import httpx  # noqa: F401 - tests swap httpx.AsyncClient through this module

from src.agents.providers import openai_compat
from src.core.config import Settings


def _key(settings: Settings) -> str:
    assert settings.deepseek_api_key  # checked before the agent runs
    return settings.deepseek_api_key.get_secret_value()


def stream(
    settings: Settings,
    model: str,
    system: str,
    history: list[dict],
    info: dict,
    tools: list[dict] | None = None,
) -> AsyncIterator[str]:
    return openai_compat.stream_chat(
        settings.deepseek_url, _key(settings), model, system, history, info, tools
    )


async def complete(settings: Settings, prompt: str, info: dict | None = None) -> str:
    return await openai_compat.complete_chat(
        settings.deepseek_url, _key(settings), settings.deepseek_model, prompt, info
    )
