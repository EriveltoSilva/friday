"""DeepSeek: the OpenAI-style chat API, over plain HTTP. No web search.

The model reasons first (reasoning_content, not shown) and then writes the answer (content).
"""

import json
from collections.abc import AsyncIterator

import httpx

from src.core.config import Settings

TIMEOUT = httpx.Timeout(30, read=300)


def _request(settings: Settings, messages: list[dict], stream: bool) -> dict:
    assert settings.deepseek_api_key  # checked before the agent runs
    body: dict = {"model": settings.deepseek_model, "messages": messages, "stream": stream}
    if stream:
        body["stream_options"] = {"include_usage": True}
    return {
        "url": f"{settings.deepseek_url.rstrip('/')}/chat/completions",
        "json": body,
        "headers": {"Authorization": f"Bearer {settings.deepseek_api_key.get_secret_value()}"},
    }


async def stream(
    settings: Settings, system: str, history: list[dict], info: dict
) -> AsyncIterator[str]:
    messages = [{"role": "system", "content": system}] + [
        {"role": "user" if m["role"] == "user" else "assistant", "content": m["text"]}
        for m in history
    ]
    async with (
        httpx.AsyncClient(timeout=TIMEOUT) as http,
        http.stream("POST", **_request(settings, messages, stream=True)) as r,
    ):
        if r.is_error:
            await r.aread()
            r.raise_for_status()
        async for line in r.aiter_lines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            chunk = json.loads(line[6:])
            if chunk.get("usage"):
                info["tokens"] = chunk["usage"].get("total_tokens")
            for choice in chunk.get("choices") or []:
                if text := (choice.get("delta") or {}).get("content"):
                    yield text


async def complete(settings: Settings, prompt: str) -> str:
    messages = [{"role": "user", "content": prompt}]
    async with httpx.AsyncClient(timeout=TIMEOUT) as http:
        r = await http.post(**_request(settings, messages, stream=False))
    r.raise_for_status()
    return (r.json()["choices"][0]["message"].get("content") or "").strip()
