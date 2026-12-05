"""Gemini: answers can search the web (Google Search grounding)."""

from collections.abc import AsyncIterator
from functools import lru_cache

from google import genai
from google.genai import types

from src.core.config import Settings


@lru_cache
def client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def _client(settings: Settings) -> genai.Client:
    assert settings.gemini_api_key  # checked before the agent runs
    return client(settings.gemini_api_key.get_secret_value())


async def stream(
    settings: Settings, system: str, history: list[dict], info: dict
) -> AsyncIterator[str]:
    contents = [types.Content(role=m["role"], parts=[types.Part(text=m["text"])]) for m in history]
    config = types.GenerateContentConfig(
        system_instruction=system,
        tools=[types.Tool(google_search=types.GoogleSearch())],
    )
    sources = info.setdefault("sources", [])
    async for chunk in await _client(settings).aio.models.generate_content_stream(
        model=settings.chat_model, contents=contents, config=config
    ):
        cand = chunk.candidates[0] if chunk.candidates else None
        meta = cand.grounding_metadata if cand else None
        for g in (meta.grounding_chunks or []) if meta else []:
            if g.web and g.web.uri and not any(s["url"] == g.web.uri for s in sources):
                sources.append({"title": g.web.title or g.web.uri, "url": g.web.uri})
        if chunk.usage_metadata and chunk.usage_metadata.total_token_count:
            info["tokens"] = chunk.usage_metadata.total_token_count
        yield chunk.text or ""


async def complete(settings: Settings, prompt: str) -> str:
    response = await _client(settings).aio.models.generate_content(
        model=settings.chat_model, contents=prompt
    )
    return (response.text or "").strip()
