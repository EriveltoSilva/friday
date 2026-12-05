"""DeepSeek: the OpenAI-style chat API, over plain HTTP. No web search; calls our tools.

The model reasons first (reasoning_content, not shown) and then writes the answer
(content) or asks for tools (tool_calls, which arrive in pieces).
"""

import json
from collections.abc import AsyncIterator

import httpx

from src.core.config import Settings

TIMEOUT = httpx.Timeout(30, read=300)


def _messages(system: str, history: list[dict]) -> list[dict]:
    """Our neutral history (providers/__init__.py) in the OpenAI shape."""
    out: list[dict] = [{"role": "system", "content": system}]
    for m in history:
        if m["role"] == "tool":
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": m["id"],
                    "content": json.dumps(m["result"], ensure_ascii=False),
                }
            )
        elif m.get("tool_calls"):
            msg: dict = {
                "role": "assistant",
                "content": m.get("text") or None,
                "tool_calls": [
                    {
                        "id": c["id"],
                        "type": "function",
                        "function": {
                            "name": c["name"],
                            "arguments": json.dumps(c["args"], ensure_ascii=False),
                        },
                    }
                    for c in m["tool_calls"]
                ],
            }
            if m.get("reasoning"):  # thinking + tools: the reasoning goes back in the same turn
                msg["reasoning_content"] = m["reasoning"]
            out.append(msg)
        else:
            role = "user" if m["role"] == "user" else "assistant"
            out.append({"role": role, "content": m["text"]})
    return out


def _request(
    settings: Settings, model: str, messages: list[dict], stream: bool, tools: list[dict] | None
) -> dict:
    assert settings.deepseek_api_key  # checked before the agent runs
    body: dict = {"model": model, "messages": messages, "stream": stream}
    if stream:
        body["stream_options"] = {"include_usage": True}
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
    return {
        "url": f"{settings.deepseek_url.rstrip('/')}/chat/completions",
        "json": body,
        "headers": {"Authorization": f"Bearer {settings.deepseek_api_key.get_secret_value()}"},
    }


async def stream(
    settings: Settings,
    model: str,
    system: str,
    history: list[dict],
    info: dict,
    tools: list[dict] | None = None,
) -> AsyncIterator[str]:
    request = _request(settings, model, _messages(system, history), True, tools)
    pending: dict[int, dict] = {}  # tool calls being assembled, by index
    reasoning = ""
    async with (
        httpx.AsyncClient(timeout=TIMEOUT) as http,
        http.stream("POST", **request) as r,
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
                delta = choice.get("delta") or {}
                reasoning += delta.get("reasoning_content") or ""
                for tc in delta.get("tool_calls") or []:
                    call = pending.setdefault(
                        tc.get("index", 0), {"id": "", "name": "", "args": ""}
                    )
                    call["id"] = tc.get("id") or call["id"]
                    fn = tc.get("function") or {}
                    call["name"] += fn.get("name") or ""
                    call["args"] += fn.get("arguments") or ""
                if text := delta.get("content"):
                    yield text
    calls = []
    for _, c in sorted(pending.items()):
        try:
            args = json.loads(c["args"] or "{}")
        except ValueError:
            args = {"_invalid": c["args"]}
        calls.append({"id": c["id"], "name": c["name"], "args": args})
    info["tool_calls"] = calls
    if reasoning:
        info["reasoning"] = reasoning


async def complete(settings: Settings, prompt: str) -> str:
    messages = [{"role": "user", "content": prompt}]
    request = _request(settings, settings.deepseek_model, messages, False, None)
    async with httpx.AsyncClient(timeout=TIMEOUT) as http:
        r = await http.post(**request)
    r.raise_for_status()
    return (r.json()["choices"][0]["message"].get("content") or "").strip()
