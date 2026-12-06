"""A model out of quota (or credit, or down): the answer carries on with the next free
one (agents/limits.py), and loops and stalls are cut short (agents/loop.py)."""

import asyncio
import datetime as dt

import httpx
import pytest
from pydantic import SecretStr

from src.agents import limits, runtime
from src.core.database import utcnow
from tests.agents.test_loop import ask, call, new_chat
from tests.conftest import signup


def http_error(
    status: int, retry_after: str | None = None, text: str = ""
) -> httpx.HTTPStatusError:
    headers = {"retry-after": retry_after} if retry_after else {}
    request = httpx.Request("POST", "https://x")
    response = httpx.Response(status, headers=headers, request=request, text=text)
    return httpx.HTTPStatusError(text or "erro", request=request, response=response)


NOW = dt.datetime(2026, 12, 6, 12, 0, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    ("exc", "kind", "seconds"),
    [
        (http_error(429), "limit", 300),
        (http_error(429, "90"), "limit", 90),
        (http_error(429, "1"), "limit", 30),  # never less than 30 s
        (http_error(429, "999999"), "limit", 86400),  # nor more than a day
        (http_error(402), "credit", 3600),
        (http_error(503), "busy", 120),
        (http_error(401), "auth", 600),
        (http_error(404), "missing", 1800),
        (http_error(502), "down", 120),
        (RuntimeError("quota exceeded, try again in 2 minutes"), "limit", 120),
        (RuntimeError("RESOURCE_EXHAUSTED retryDelay: '45s'"), "limit", 45),
    ],
)
def test_limit_from(exc, kind, seconds):
    assert limits.limit_from(exc, NOW) == (kind, NOW + dt.timedelta(seconds=seconds))


def test_retry_after_as_a_date():
    exc = http_error(429, "Sun, 06 Dec 2026 12:10:00 GMT")
    assert limits.limit_from(exc, NOW) == ("limit", NOW + dt.timedelta(minutes=10))


def test_other_errors_are_not_limits():
    assert limits.limit_from(ValueError("partiu"), NOW) is None
    assert limits.limit_from(http_error(400), NOW) is None


async def test_marks_keep_the_latest(settings):
    later = utcnow() + dt.timedelta(hours=1)
    await limits.mark("gemini", "limit", later)
    await limits.mark("gemini", "busy", utcnow() + dt.timedelta(minutes=1))  # sooner: ignored
    assert (await limits.limited())["gemini"] == ("limit", later)
    await limits.mark("deepseek", "down", utcnow() - dt.timedelta(seconds=1))  # already over
    assert "deepseek" not in await limits.limited()


async def test_a_model_out_of_quota_hands_over(settings, client, agent, monkeypatch):
    settings.deepseek_api_key = SecretStr("fake")
    fake = runtime.stream_answer
    seen = []

    def stream_answer(settings, model, system, history, info, tools=None):
        seen.append((model, system))
        if model.startswith("gemini"):
            raise http_error(429, "120")
        return fake(settings, model, system, history, info, tools)

    monkeypatch.setattr(runtime, "stream_answer", stream_answer)
    auth = await signup(client)
    chat_id = await new_chat(client, auth, model="gemini-3.8-flash")
    _, events = await ask(client, auth, chat_id, "Resume o relatório de março")
    switch = next(e for e in events if e["type"] == "switch")
    assert switch["model"] == settings.deepseek_model
    assert "limite" in switch["detail"]
    assert events[-1]["type"] == "done"
    assert events[-1]["message"]["model"] == settings.deepseek_model
    handed = seen[-1][1]
    assert "«Resume o relatório de março»" in handed and "Passagem" in handed
    assert "gemini" in await limits.limited()

    # the next question goes straight to the free model
    seen.clear()
    await ask(client, auth, chat_id, "E abril?")
    assert seen[0][0] == settings.deepseek_model


async def test_no_free_model_left_is_an_error(settings, client, agent, monkeypatch):
    def stream_answer(settings, model, system, history, info, tools=None):
        raise http_error(402)

    monkeypatch.setattr(runtime, "stream_answer", stream_answer)
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    _, events = await ask(client, auth, chat_id)
    assert events[-1] == {"type": "error", "detail": events[-1]["detail"], "code": "E12"}


async def test_the_same_call_four_times_is_refused(settings, client, agent):
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    same = call("search_history", query="nada")
    agent["script"] = [{"tool_calls": [{**same, "id": f"c{i}"}]} for i in range(4)]
    _, events = await ask(client, auth, chat_id)
    statuses = [e["status"] for e in events if e["type"] == "tool"]
    assert statuses == ["done", "done", "done", "refused"]
    history = agent["stream"][-1]["history"]
    assert "nada mudou" in history[-1]["result"]["error"]


async def test_a_tool_that_keeps_failing_is_stopped(settings, client, agent, monkeypatch):
    import dataclasses

    from src.agents.tools import TOOLS

    async def boom(ctx, args):
        return {"error": "não deu"}

    monkeypatch.setitem(
        TOOLS, "search_history", dataclasses.replace(TOOLS["search_history"], run=boom)
    )
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    agent["script"] = [
        {"tool_calls": [call("search_history", f"c{i}", query=str(i))]} for i in range(4)
    ]
    _, events = await ask(client, auth, chat_id)
    statuses = [e["status"] for e in events if e["type"] == "tool"]
    assert statuses == ["error", "error", "error", "refused"]


async def test_a_model_that_stops_sending_is_cut(settings, client, agent, monkeypatch):
    settings.agent_stall_seconds = 0.6

    async def stream_answer(settings, model, system, history, info, tools=None):
        yield "Comecei"
        await asyncio.sleep(5)
        yield "nunca"

    monkeypatch.setattr(runtime, "stream_answer", stream_answer)
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    _, events = await ask(client, auth, chat_id)
    assert {"type": "error", "detail": events[-2]["detail"], "code": "E19"} in events
    assert events[-1]["message"]["content"] == "Comecei"


async def test_audit_keeps_only_the_length_of_typed_text(settings, client, agent):
    from sqlalchemy import select

    from src.agents.models import ToolCall
    from src.core import database

    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    agent["script"] = [
        {"tool_calls": [call("remember", fact="Gosta de tabelas", category="outro")]}
    ]
    await ask(client, auth, chat_id)
    async with database.get_sessionmaker()() as db:
        saved = (await db.scalars(select(ToolCall))).one()
    assert saved.arguments == {"fact": "[16 caracteres]", "category": "outro"}
