"""The model on the user's own PC: the Ollama the desktop app finds there (only the desktop
app offers it; the web never does). Model ids are "pc:<ollama name>".

Whose PC: info["user_id"] (the loop sets it). The server asks the paired PC
(devices/hub.py, like the pc_* tools) with the request in the OpenAI shape; the app sends
it to Ollama on 127.0.0.1 and sends the text back piece by piece (progress {"delta"}),
then the tool calls and the tokens. The conversation never goes to a cloud model: when
the PC or its Ollama fails, it says so (PcModelError, error E21), with no fallback
(chats/services/answer_services.py).
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator

from src.agents import usage
from src.agents.providers import openai_compat
from src.core.config import Settings

PREFIX = "pc:"
TIMEOUT = 300.0


class PcModelError(Exception):
    pass


async def stream(
    settings: Settings,
    model: str,
    system: str,
    history: list[dict],
    info: dict,
    tools: list[dict] | None = None,
) -> AsyncIterator[str]:
    from src.devices import hub  # lazily: devices imports the agent's tools

    user_id = info.get("user_id") or (usage.scope.get() or {}).get("user_id")
    if user_id is None:
        raise PcModelError("sem utilizador: o modelo do PC só responde numa conversa")
    args = {
        "model": model.removeprefix(PREFIX),
        "messages": openai_compat.messages(system, history),
        "tools": [{"type": "function", "function": t} for t in tools or []],
    }
    pieces: asyncio.Queue[str] = asyncio.Queue()

    def heard(ev: dict) -> None:
        if isinstance(ev.get("delta"), str):
            pieces.put_nowait(ev["delta"])

    asked = asyncio.create_task(hub.ask(user_id, "llm", args, TIMEOUT, heard))
    written = openai_compat.TextCalls({t["name"] for t in tools or []})
    try:
        while not (asked.done() and pieces.empty()):
            got = asyncio.ensure_future(pieces.get())
            await asyncio.wait({got, asked}, return_when=asyncio.FIRST_COMPLETED)
            if got.done():
                if text := written.push(got.result()):
                    yield text
            else:
                got.cancel()
        try:
            result = asked.result()
        except hub.Offline as e:
            raise PcModelError("o teu PC não está ligado ao BAIO") from e
    finally:
        if not asked.done():
            asked.cancel()
            with contextlib.suppress(BaseException):
                await asked
    if not result.get("ok"):
        raise PcModelError(result.get("error") or "o Ollama do PC falhou")
    rest, in_text = written.finish()
    if rest.strip() and not in_text:
        yield rest
    info["tool_calls"] = result.get("tool_calls") or in_text
    openai_compat.usage(info, result.get("usage"))


async def complete(settings: Settings, prompt: str, info: dict | None = None) -> str:
    raise PcModelError("o modelo do PC só responde nas conversas")  # pragma: no cover
