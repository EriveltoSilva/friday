"""The OpenAI chat API shape, over plain HTTP: DeepSeek, the bank's own server (vLLM, LM
Studio, llama.cpp, SGLang, LiteLLM) and the Ollama of the user's PC all speak it.

    messages(system, history)                       our neutral history in this shape
    stream_chat(url, key, model, system, history, info, tools)   the answer, in pieces
    complete_chat(url, key, model, prompt, info)    one short answer
    TextCalls                                       tool calls a model writes as text

Small local models often write their tool calls in the text instead of `tool_calls`
(`<tool_call>{"name": …, "arguments": …}</tool_call>`, or a ```json block): TextCalls holds
the text back from the first sign of one, and reads them at the end (OpenJarvis reads the
same tags in agents/hybrid/toolorchestra.py).
"""

import json
import re
from collections.abc import AsyncIterator

import httpx

TIMEOUT = httpx.Timeout(30, read=300)
TAGGED = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
FENCED = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)
OPENERS = ("<tool_call>", "```")


def messages(system: str, history: list[dict]) -> list[dict]:
    """Our neutral history (providers/__init__.py) in the OpenAI shape."""
    out: list[dict] = [{"role": "system", "content": system}]
    for m in history:
        if m["role"] == "tool":
            content = json.dumps(m["result"], ensure_ascii=False)
            out.append({"role": "tool", "tool_call_id": m["id"], "content": content})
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


def _headers(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"} if key else {}


def usage(info: dict, used: dict | None) -> None:
    """The tokens of a call, in `info`: total, in (the prompt) and out (the answer)."""
    if not used:
        return
    info["tokens"] = used.get("total_tokens") or (
        (used.get("prompt_tokens") or 0) + (used.get("completion_tokens") or 0)
    )
    info["tokens_in"] = used.get("prompt_tokens") or 0
    info["tokens_out"] = used.get("completion_tokens") or 0


class TextCalls:
    """Tool calls written in the text: what may be shown goes out at once; from the first
    sign of a call (or the start of one, cut between pieces) it waits for the end."""

    def __init__(self, names: set[str]):
        self.names = names
        self.held = ""

    def push(self, piece: str) -> str:
        if not self.names:
            return piece
        text = self.held + piece
        starts = [i for i in (text.find(o) for o in OPENERS) if i >= 0]
        if starts:
            cut = min(starts)
        else:  # the end may be the start of an opener: keep it
            cut = next(
                (
                    len(text) - n
                    for n in range(min(len(text), 11), 0, -1)
                    if any(o.startswith(text[-n:]) for o in OPENERS)
                ),
                len(text),
            )
        self.held = text[cut:]
        return text[:cut]

    def finish(self) -> tuple[str, list[dict]]:
        """(what is left to show, the calls read from what was held)."""
        calls, rest = [], self.held
        for pattern in (TAGGED, FENCED):
            for m in pattern.finditer(rest):
                try:
                    raw = json.loads(m.group(1))
                except ValueError:
                    continue
                name = raw.get("name") if isinstance(raw, dict) else None
                if name not in self.names:
                    continue
                args = raw.get("arguments", raw.get("parameters", {}))
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {"_invalid": args}
                calls.append({"id": f"text{len(calls)}", "name": name, "args": args or {}})
                rest = rest.replace(m.group(0), "")
        self.held = ""
        return rest, calls


async def stream_chat(
    url: str,
    key: str,
    model: str,
    system: str,
    history: list[dict],
    info: dict,
    tools: list[dict] | None = None,
) -> AsyncIterator[str]:
    body: dict = {
        "model": model,
        "messages": messages(system, history),
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
    pending: dict[int, dict] = {}  # tool calls being assembled, by index
    reasoning = ""
    written = TextCalls({t["name"] for t in tools or []})
    async with (
        httpx.AsyncClient(timeout=TIMEOUT) as http,
        http.stream(
            "POST", f"{url.rstrip('/')}/chat/completions", json=body, headers=_headers(key)
        ) as r,
    ):
        if r.is_error:
            await r.aread()
            r.raise_for_status()
        async for line in r.aiter_lines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            chunk = json.loads(line[6:])
            usage(info, chunk.get("usage"))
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
                if text := written.push(delta.get("content") or ""):
                    yield text
    calls = []
    for _, c in sorted(pending.items()):
        try:
            args = json.loads(c["args"] or "{}")
        except ValueError:
            args = {"_invalid": c["args"]}
        calls.append({"id": c["id"] or f"call{len(calls)}", "name": c["name"], "args": args})
    rest, in_text = written.finish()
    if rest.strip() and not in_text:
        yield rest
    info["tool_calls"] = calls or in_text
    if reasoning:
        info["reasoning"] = reasoning


async def complete_chat(
    url: str, key: str, model: str, prompt: str, info: dict | None = None
) -> str:
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False}
    async with httpx.AsyncClient(timeout=TIMEOUT) as http:
        r = await http.post(f"{url.rstrip('/')}/chat/completions", json=body, headers=_headers(key))
    r.raise_for_status()
    data = r.json()
    if info is not None:
        usage(info, data.get("usage"))
    return (data["choices"][0]["message"].get("content") or "").strip()


async def list_models(url: str, key: str) -> list[str]:
    """The models the server offers (`GET /v1/models`)."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(10)) as http:
        r = await http.get(f"{url.rstrip('/')}/models", headers=_headers(key))
    r.raise_for_status()
    return [m["id"] for m in r.json().get("data", []) if m.get("id")]
