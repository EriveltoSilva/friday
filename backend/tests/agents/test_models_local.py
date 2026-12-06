"""O7: the OpenAI-compatible provider (the bank's server), the model on the user's PC,
tool calls written as text, the usage and its cost, routing by complexity."""

import asyncio
import json
import uuid

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from src.agents import errors, routing, runtime, usage
from src.agents.models import ModelUsage
from src.agents.providers import known, local, offered, openai_compat, pc, provider_of
from src.core.config import Settings
from src.core.database import get_sessionmaker
from tests.agents.test_loop import ask, new_chat
from tests.conftest import signup


def test_text_calls_are_held_back_and_read():
    calls = openai_compat.TextCalls({"weather", "calculator"})
    shown = "".join(
        calls.push(p)
        for p in [
            "Vou ver. <tool", '_call>{"name": "weather", "arguments": {"city": "Luanda"}}',
            "</tool_call> e ", '```json\n{"name": "calculator", "arguments": "{\\"x\\": 1}"}\n```',
            '<tool_call>{"name": "nope"}</tool_call><tool_call>{bad}</tool_call>',
        ]
    )  # fmt: skip
    assert shown == "Vou ver. "
    rest, found = calls.finish()
    assert [(c["name"], c["args"]) for c in found] == [
        ("weather", {"city": "Luanda"}),
        ("calculator", {"x": 1}),
    ]
    assert "nope" in rest  # an unknown tool stays text
    plain = openai_compat.TextCalls(set())
    assert plain.push("<tool_call>") == "<tool_call>"  # no tools: nothing to hold
    holder = openai_compat.TextCalls({"t"})
    assert holder.push("custa 3 <") == "custa 3 "  # could be an opener
    assert holder.push("5 kz") == "<5 kz"
    bad = openai_compat.TextCalls({"t"})
    bad.push('<tool_call>{"name": "t", "arguments": "{oops"}</tool_call>')
    assert bad.finish()[1][0]["args"] == {"_invalid": "{oops"}


@pytest.fixture
def server(monkeypatch):
    """A fake OpenAI-compatible server: records requests, answers what the test sets."""
    seen: list[httpx.Request] = []
    answers: dict = {}
    real = httpx.AsyncClient

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/models"):
            return answers.get("models") or httpx.Response(
                200, json={"data": [{"id": "qwen3-32b"}]}
            )
        return answers["chat"]

    monkeypatch.setattr(
        openai_compat.httpx, "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(handle), **kw),
    )  # fmt: skip
    local._cache.update(url="", at=0.0, models=[])
    yield seen, answers
    local._cache.update(url="", at=0.0, models=[])


def sse(*chunks) -> httpx.Response:
    return httpx.Response(200, text="\n".join(f"data: {json.dumps(c)}" for c in chunks))


async def test_the_banks_server(server):
    seen, answers = server
    s = Settings(local_llm_url="http://llm.banco:8001/v1")
    assert await local.refresh(s) == ["local:qwen3-32b"]
    assert await local.refresh(s) == ["local:qwen3-32b"] and len(seen) == 1  # kept 5 minutes
    assert ("local:qwen3-32b", "qwen3-32b", "No servidor do banco", "local") in offered(s)
    assert known(s, "local:qwen3-32b") and provider_of(s, "local:qwen3-32b") == "local"
    assert not known(Settings(), "local:x") and offered(Settings()) == offered(Settings())

    answers["chat"] = sse(
        {"choices": [{"delta": {"content": "Vou "}}]},
        {
            "choices": [
                {"delta": {"content": 'ver <tool_call>{"name": "weather", "arguments": {}}'}}
            ]
        },
        {"choices": [{"delta": {"content": "</tool_call>"}}]},
        {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 4}},
    )
    info: dict = {}
    tools = [{"name": "weather", "description": "", "parameters": {}}]
    pieces = [
        p
        async for p in runtime.stream_answer(
            s, "local:qwen3-32b", "persona", [{"role": "user", "text": "tempo?"}], info, tools
        )
    ]
    assert "".join(pieces) == "Vou ver "
    assert info["tool_calls"][0]["name"] == "weather"
    assert (info["tokens"], info["tokens_in"], info["tokens_out"]) == (14, 10, 4)
    body = json.loads(seen[-1].content)
    assert body["model"] == "qwen3-32b" and "Authorization" not in seen[-1].headers

    answers["chat"] = httpx.Response(
        200, json={"choices": [{"message": {"content": " ok "}}], "usage": {"total_tokens": 3}}
    )
    keyed = s.model_copy(update={"local_llm_key": SecretStr("segredo")})
    assert await local.complete(keyed, "olá") == "ok"
    assert seen[-1].headers["Authorization"] == "Bearer segredo"

    answers["models"] = httpx.Response(500)
    local._cache.update(at=0.0)
    assert await local.refresh(s) == ["local:qwen3-32b"]  # down: the last ones read
    assert await local.refresh(Settings()) == []


async def test_models_listed_and_accepted(settings, client, server):
    auth = await signup(client)
    settings.local_llm_url = "http://llm.banco:8001/v1"
    try:
        ids = [m["id"] for m in (await client.get("/chats/models", headers=auth)).json()]
        assert "local:qwen3-32b" in ids and not any(i.startswith("pc:") for i in ids)
        r = await client.post("/chats", headers=auth, json={"model": "pc:qwen3:8b"})
        assert r.status_code == 201 and r.json()["model"] == "pc:qwen3:8b"
        bad = await client.post("/chats", headers=auth, json={"model": "pc:a b"})
        assert bad.status_code == 400
    finally:
        settings.local_llm_url = ""


async def test_the_pc_model(monkeypatch):
    from src.devices import hub

    async def ask(user_id, cmd, args, timeout, on_progress):
        assert cmd == "llm" and args["model"] == "qwen3:8b"
        assert args["messages"][0] == {"role": "system", "content": "persona"}
        for piece in ["Olá", ", Ana"]:
            on_progress({"delta": piece})
            await asyncio.sleep(0)
        on_progress({"other": 1})
        return {"ok": True, "tool_calls": [{"id": "a", "name": "weather", "args": {}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2}}  # fmt: skip

    monkeypatch.setattr(hub, "ask", ask)
    s = Settings()
    token = usage.scope.set({"user_id": uuid.uuid4()})
    try:
        info: dict = {}
        tools = [{"name": "weather", "description": "", "parameters": {}}]
        got = [p async for p in pc.stream(s, "pc:qwen3:8b", "persona", [], info, tools)]
        assert got == ["Olá", ", Ana"]
        assert info["tool_calls"][0]["name"] == "weather" and info["tokens"] == 5

        async def offline(*a, **k):
            raise hub.Offline

        monkeypatch.setattr(hub, "ask", offline)
        with pytest.raises(pc.PcModelError, match="não está ligado"):
            [p async for p in pc.stream(s, "pc:x", "p", [], {})]

        async def failed(*a, **k):
            return {"ok": False, "error": "o modelo x não está no Ollama"}

        monkeypatch.setattr(hub, "ask", failed)
        with pytest.raises(pc.PcModelError, match="não está no Ollama") as e:
            [p async for p in pc.stream(s, "pc:x", "p", [], {})]
        assert errors.explain(e.value) == errors.AppError(
            "E21", "O Ollama do teu PC não respondeu. Abre-o.", None
        )  # no kind: never handed to a cloud model
    finally:
        usage.scope.reset(token)
    with pytest.raises(pc.PcModelError, match="sem utilizador"):
        [p async for p in pc.stream(s, "pc:x", "p", [], {})]


async def test_the_pc_model_never_falls_back(settings, client, agent, monkeypatch):
    auth = await signup(client)
    chat_id = (await client.post("/chats", headers=auth, json={"model": "pc:qwen3:8b"})).json()[
        "id"
    ]

    async def down(settings, model, system, history, info, tools=None):
        raise pc.PcModelError("o teu PC não está ligado ao BAIO")
        yield ""  # pragma: no cover

    monkeypatch.setattr(runtime, "stream_answer", down)
    _, events = await ask(client, auth, chat_id, "olá")
    assert not any(e["type"] == "switch" for e in events)
    assert next(e for e in events if e["type"] == "error")["code"] == "E21"


def test_cost():
    s = Settings(model_prices={"m": [1.0, 2.0]})
    assert usage.cost(s, "m", 1_000_000, 500_000) == 2.0
    assert usage.cost(s, "free", 10, 10) == 0.0
    assert usage._split({"tokens": 9}) == (9, 0)
    assert usage._split({"tokens_in": 4, "tokens_out": None}) == (4, 0)


async def test_every_call_is_recorded(settings, client, agent):
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    await ask(client, auth, chat_id, "olá")
    async with get_sessionmaker()() as db:
        rows = (await db.scalars(select(ModelUsage))).all()
    answer = next(r for r in rows if r.kind == "answer")
    assert str(answer.chat_id) == chat_id and answer.run_id and answer.user_id
    assert answer.tokens_in == 42 and answer.ok and answer.first_ms is not None


async def test_small_jobs_are_recorded(settings, monkeypatch):
    """The real runtime.complete (no `agent` fixture), over a fake provider: never the network."""
    from src.agents import providers

    async def small(settings, prompt, info=None):
        info.update(tokens_in=7, tokens_out=3)
        return "título"

    async def broken(settings, prompt, info=None):
        raise RuntimeError("caiu")

    fake = type("Fake", (), {"complete": staticmethod(small)})
    monkeypatch.setattr(providers, "provider", lambda settings, model=None: fake)
    monkeypatch.setattr(runtime, "provider", lambda settings, model=None: fake)
    settings.model_prices = {providers.model_name(settings): [1.0, 1.0]}
    assert await runtime.complete(settings, "um título") == "título"
    fake.complete = staticmethod(broken)
    with pytest.raises(RuntimeError):
        await runtime.complete(settings, "outro")
    async with get_sessionmaker()() as db:
        smalls = (await db.scalars(select(ModelUsage).where(ModelUsage.kind == "small"))).all()
    ok = next(r for r in smalls if r.ok)
    assert (ok.tokens_in, ok.tokens_out, ok.cost) == (7, 3, 0.00001)
    assert any(not r.ok for r in smalls)
    await usage.record(settings, "m", {}, 1, kind="small")  # no scope: a system call
    token = usage.scope.set({"user_id": "not-a-uuid"})
    await usage.record(settings, "m", {}, 1)  # never fails the call
    usage.scope.reset(token)


@pytest.mark.parametrize(
    ("question", "tools", "work"),
    [
        ("Olá, tudo bem?", 0, False),
        ("Que horas são em Luanda?", 0, False),
        ("Analisa este relatório e compara com o do ano passado", 0, True),
        ("x" * 700, 0, True),
        ("a\nb\nc\nd\ne\nf", 0, True),
        ("Quem? Onde? Quando?", 0, True),
        ("E depois?", 3, True),
    ],
)
def test_is_work(question, tools, work):
    assert routing.is_work(question, tools) == work


async def test_routing(settings, client, agent):
    s = Settings().model_copy(update={
        "deepseek_api_key": SecretStr("k"), "route_simple_model": "deepseek-flash",
        "route_strong_model": "deepseek-v4-pro",
    })  # fmt: skip
    assert routing.route(s, "olá") == "deepseek-flash"
    assert routing.route(s, "faz um plano passo a passo") == "deepseek-v4-pro"
    assert routing.route(s.model_copy(update={"route_simple_model": ""}), "olá") is None  # off
    keyless = s.model_copy(update={"deepseek_api_key": None})
    assert routing.route(keyless, "olá") is None  # a model that can't run here

    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    key = settings.deepseek_api_key
    settings.route_simple_model, settings.route_strong_model = "deepseek-flash", "deepseek-v4-pro"
    settings.deepseek_api_key = SecretStr("k")  # the fake model answers: nothing leaves
    try:
        await ask(client, auth, chat_id, "olá")
        await ask(client, auth, chat_id, "Analisa os números e prepara um relatório")
        assert [c["model"] for c in agent["stream"]] == ["deepseek-flash", "deepseek-v4-pro"]
        own = (await client.post("/chats", headers=auth, json={"model": "deepseek-flash"})).json()
        await ask(client, auth, own["id"], "Analisa tudo")
        assert agent["stream"][-1]["model"] == "deepseek-flash"  # its own model wins
    finally:
        settings.route_simple_model = settings.route_strong_model = ""
        settings.deepseek_api_key = key
