"""The agent loop: the model answers, or asks for tools; their results go back to it;
again, until it answers with text alone or a limit stops it.

    run_agent(ctx, run_id, model, system, history, state)    the events of one run
    resolve_pending(ctx, run_id, state, approve)             after the user's yes or no
    run_voice_tool(ctx, name, args)                          one tool, asked by the voice

Events (what the chat streams to the browser):
    {"type": "delta", "text"}                    a piece of the answer
    {"type": "tool", "name", "status", "label"}  a tool ran (or failed, or was refused)
    {"type": "confirm", "call": {"id", "name", "label"}}   an irreversible tool waits
    {"type": "error", "detail"}                  a limit was reached

`state` is a plain dict, saved in the run while it waits for a confirmation:
    text, steps (the tool rounds, in the provider-neutral history shape), sources,
    tools (what the message will show), pending, n_steps, tokens, status
"""

import time
from collections.abc import AsyncIterator
from contextlib import aclosing

from src.agents import runs, runtime
from src.agents.enums import Channel, Risk, ToolCallStatus
from src.agents.tools import TOOLS, Tool, ToolContext, specs


def new_state() -> dict:
    return {
        "text": "",
        "steps": [],
        "sources": [],
        "tools": [],
        "pending": None,
        "n_steps": 0,
        "tokens": 0,
        "status": "running",
    }


async def _execute(tool: Tool, ctx: ToolContext, args: dict) -> tuple[dict, ToolCallStatus, int]:
    start = time.monotonic()
    try:
        result = await tool.run(ctx, args)
        status = ToolCallStatus.ERROR if "error" in result else ToolCallStatus.DONE
    except Exception as e:
        result, status = {"error": f"a ferramenta falhou: {e}"}, ToolCallStatus.ERROR
    return result, status, round((time.monotonic() - start) * 1000)


def _done(state: dict, call: dict, name: str, result: dict, status: str, label: str) -> dict:
    state["steps"].append({"role": "tool", "id": call["id"], "name": name, "result": result})
    state["tools"].append({"name": name, "status": status, "label": label})
    return {"type": "tool", "name": name, "status": status, "label": label}


async def _handle_calls(
    ctx: ToolContext, run_id, calls: list[dict], state: dict
) -> AsyncIterator[dict]:
    queue = list(calls)
    while queue:
        call = queue.pop(0)
        tool = TOOLS.get(call["name"])
        if tool is None:
            result = {"error": f"não existe a ferramenta {call['name']}"}
            yield _done(state, call, call["name"], result, ToolCallStatus.ERROR, call["name"])
            continue
        if tool.risk == Risk.IRREVERSIBLE:
            args, label = (
                await tool.prepare(ctx, call["args"])
                if tool.prepare
                else (call["args"], tool.label(call["args"]))
            )
            call_id = await runs.record_call(
                user_id=ctx.user_id,
                chat_id=ctx.chat_id,
                run_id=run_id,
                channel=ctx.channel,
                tool_name=tool.name,
                risk=tool.risk,
                arguments=args,
                status=ToolCallStatus.PENDING,
                needs_confirmation=True,
            )
            state["pending"] = {
                "tool_call_id": str(call_id),
                "call": {**call, "args": args},
                "label": label,
                "remaining": queue,
            }
            yield {
                "type": "confirm",
                "call": {"id": str(call_id), "name": tool.name, "label": label},
            }
            return
        result, status, ms = await _execute(tool, ctx, call["args"])
        await runs.record_call(
            user_id=ctx.user_id,
            chat_id=ctx.chat_id,
            run_id=run_id,
            channel=ctx.channel,
            tool_name=tool.name,
            risk=tool.risk,
            arguments=call["args"],
            status=status,
            result=result,
            duration_ms=ms,
        )
        yield _done(state, call, tool.name, result, status, tool.label(call["args"]))


async def resolve_pending(
    ctx: ToolContext, run_id, state: dict, approve: bool
) -> AsyncIterator[dict]:
    """The user answered the confirmation: run the tool (or not), then the rest of its round."""
    pending = state["pending"]
    state["pending"] = None
    call, tool = pending["call"], TOOLS[pending["call"]["name"]]
    if approve:
        result, status, ms = await _execute(tool, ctx, call["args"])
    else:
        result, status, ms = (
            {"error": "o utilizador recusou esta ação"},
            ToolCallStatus.REFUSED,
            None,
        )
    await runs.update_call(
        pending["tool_call_id"], status, result, confirmed=approve, duration_ms=ms
    )
    label = pending["label"] if approve else f"Recusado: {pending['label']}"
    yield _done(state, call, tool.name, result, status, label)
    async for event in _handle_calls(ctx, run_id, pending["remaining"], state):
        yield event


def _limit(state: dict, why: str) -> dict:
    state["status"] = "limit"
    return {"type": "error", "detail": f"Parei aqui: {why}."}


async def run_agent(
    ctx: ToolContext, run_id, model: str, system: str, history: list[dict], state: dict
) -> AsyncIterator[dict]:
    settings = ctx.settings
    started = time.monotonic()
    tools = specs(ctx.channel)
    while True:
        if await runs.cancelled(run_id):
            state["status"] = "cancelled"
            return
        if state["n_steps"] >= settings.agent_max_steps:
            yield _limit(state, f"atingi o limite de {settings.agent_max_steps} passos")
            return
        if state["tokens"] >= settings.agent_max_tokens:
            yield _limit(state, "atingi o limite de tokens desta resposta")
            return
        state["n_steps"] += 1
        info: dict = {}
        step_text = ""
        stream = runtime.stream_answer(
            settings, model, system, history + state["steps"], info, tools
        )
        async with aclosing(stream):
            async for piece in stream:
                if runs.cancelled_here(run_id):
                    state["status"] = "cancelled"
                    return
                if time.monotonic() - started > settings.agent_max_seconds:
                    yield _limit(state, "a resposta passou do tempo máximo")
                    return
                if piece:
                    step_text += piece
                    state["text"] += piece
                    yield {"type": "delta", "text": piece}
        state["tokens"] += info.get("tokens") or 0
        for source in info.get("sources") or []:
            if source not in state["sources"]:
                state["sources"].append(source)
        calls = info.get("tool_calls") or []
        if not calls:
            state["status"] = "done"
            return
        step = {"role": "model", "text": step_text, "tool_calls": calls}
        if info.get("reasoning"):
            step["reasoning"] = info["reasoning"]
        state["steps"].append(step)
        async for event in _handle_calls(ctx, run_id, calls, state):
            yield event
        if state["pending"]:
            state["status"] = "waiting"
            return


async def run_voice_tool(ctx: ToolContext, name: str, args: dict) -> dict:
    """A tool the voice model asked for, run here so it is checked and recorded like text."""
    tool = TOOLS.get(name)
    allowed = tool is not None and tool.voice and tool.risk != Risk.IRREVERSIBLE
    if not allowed:
        result = {"error": f"a ferramenta {name} não está disponível por voz"}
        status, ms = ToolCallStatus.REFUSED, None
    else:
        assert tool is not None
        result, status, ms = await _execute(tool, ctx, args)
    await runs.record_call(
        user_id=ctx.user_id,
        chat_id=ctx.chat_id,
        run_id=None,
        channel=Channel.VOICE,
        tool_name=name[:64],
        risk=tool.risk if tool else "unknown",
        arguments=args,
        status=status,
        result=result,
        duration_ms=ms,
    )
    return result
