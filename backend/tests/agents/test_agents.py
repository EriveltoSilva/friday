"""The agent without a conversation: providers, prompts, context, errors."""

import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from src.agents import runtime
from src.agents.context import build_chat_context, conversation_so_far
from src.agents.providers import deepseek, gemini, missing_key, model_name, provider_name
from src.core.config import Settings


def said(role: str, content: str) -> SimpleNamespace:
    return SimpleNamespace(role=role, content=content)


def test_provider_choice():
    s = Settings(chat_provider="auto", gemini_api_key=SecretStr("g"), deepseek_api_key=None)
    assert provider_name(s) == "gemini" and model_name(s) == s.chat_model
    assert missing_key(s) is None
    s.deepseek_api_key = SecretStr("d")
    assert provider_name(s) == "deepseek" and model_name(s) == s.deepseek_model
    s.chat_provider = "gemini"
    assert provider_name(s) == "gemini"
    s.chat_provider, s.deepseek_api_key = "deepseek", None
    assert missing_key(s) == "DEEPSEEK_API_KEY"


def test_context_keeps_the_newest_that_fit():
    recent = [said("assistant", "olá"), said("user", "a" * 50), said("assistant", "b" * 50)]
    recent.append(said("user", "pergunta"))
    system, history = build_chat_context(
        user_name="Ana", summary="", recent=recent, budget_chars=70
    )
    # the oldest don't fit; the history still starts with the user
    assert history == [{"role": "user", "text": "pergunta"}]
    assert "omitidas" in system

    text = conversation_so_far("o início", [said("user", "olá"), said("assistant", "bom dia")])
    assert text.startswith("Resumo do início:\no início")
    assert text.endswith("Utilizador: olá\n\nTu: bom dia")
    assert "olá" not in conversation_so_far("", [said("user", "olá")], limit=5)


def test_model_errors_are_short():
    class Quota(Exception):
        code = 429

    class Down(Exception):
        code = 503

    assert "429" in runtime.model_error(Quota())
    assert "indisponível (503)" in runtime.model_error(Down())
    assert runtime.model_error(ValueError("linha 1\nlinha 2")) == "O modelo falhou: linha 1"


async def test_title_falls_back_to_the_question(monkeypatch):
    async def broken(settings, prompt):
        raise RuntimeError("sem rede")

    monkeypatch.setattr(runtime, "complete", broken)
    assert await runtime.make_title(Settings(), "Qual é a norma?\nmais", "x") == "Qual é a norma?"


@pytest.fixture
def mock_http(monkeypatch):
    """DeepSeek's HTTP calls go to `handler` instead of the internet."""
    sent: dict = {}
    real = httpx.AsyncClient

    def use(handler):
        def recording(request: httpx.Request) -> httpx.Response:
            sent.update(
                url=str(request.url),
                body=json.loads(request.content),
                auth=request.headers["Authorization"],
            )
            return handler(request)

        monkeypatch.setattr(
            deepseek.httpx,
            "AsyncClient",
            lambda **kw: real(transport=httpx.MockTransport(recording), **kw),
        )
        return sent

    return use


async def test_deepseek_stream(mock_http):
    """The reasoning is skipped, the answer comes in pieces, the tokens at the end."""
    lines = [
        'data: {"choices":[{"delta":{"content":null,"reasoning_content":"hmm"}}]}',
        'data: {"choices":[{"delta":{"content":"Olá"}}]}',
        "",
        'data: {"choices":[{"delta":{"content":", Ana."}}]}',
        'data: {"choices":[],"usage":{"total_tokens":7}}',
        "data: [DONE]",
    ]
    sent = mock_http(lambda r: httpx.Response(200, text="\n".join(lines)))
    s = Settings(chat_provider="deepseek", deepseek_api_key=SecretStr("k"))
    info: dict = {}
    history = [{"role": "user", "text": "olá"}, {"role": "model", "text": "x"}]
    pieces = [p async for p in runtime.stream_answer(s, s.deepseek_model, "persona", history, info)]
    assert pieces == ["Olá", ", Ana."]
    assert info["tokens"] == 7
    assert sent["url"] == "https://api.deepseek.com/chat/completions"
    assert sent["auth"] == "Bearer k"
    assert [m["role"] for m in sent["body"]["messages"]] == ["system", "user", "assistant"]


async def test_deepseek_errors_and_complete(mock_http):
    s = Settings(chat_provider="deepseek", deepseek_api_key=SecretStr("k"))
    mock_http(lambda r: httpx.Response(429, json={"error": "quota"}))
    with pytest.raises(httpx.HTTPStatusError):
        [p async for p in runtime.stream_answer(s, s.deepseek_model, "persona", [], {})]

    mock_http(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": " Título "}}]})
    )
    assert await runtime.complete(s, "dá um título") == "Título"


async def test_gemini_stream_keeps_the_sources(monkeypatch):
    def chunk(text, uri=None, tokens=None):
        web = SimpleNamespace(uri=uri, title="Página") if uri else None
        meta = SimpleNamespace(grounding_chunks=[SimpleNamespace(web=web)] if web else None)
        part = SimpleNamespace(text=text, thought=False, function_call=None)
        return SimpleNamespace(
            candidates=[
                SimpleNamespace(grounding_metadata=meta, content=SimpleNamespace(parts=[part]))
            ],
            usage_metadata=SimpleNamespace(total_token_count=tokens),
        )

    async def chunks():
        for c in [chunk("Olá", "https://a.ao"), chunk(", Ana", "https://a.ao", tokens=9)]:
            yield c

    class Models:
        async def generate_content_stream(self, model, contents, config):
            return chunks()

        async def generate_content(self, model, contents):
            return SimpleNamespace(text=" resumo ")

    fake = SimpleNamespace(aio=SimpleNamespace(models=Models()))
    monkeypatch.setattr(gemini, "client", lambda key: fake)
    s = Settings(chat_provider="gemini", gemini_api_key=SecretStr("g"))
    info: dict = {}
    pieces = [
        p
        async for p in runtime.stream_answer(
            s, s.chat_model, "persona", [{"role": "user", "text": "olá"}], info
        )
    ]
    assert pieces == ["Olá", ", Ana"]
    assert info == {
        "sources": [{"title": "Página", "url": "https://a.ao"}],
        "tokens": 9,
        "tool_calls": [],
    }
    assert await runtime.complete(s, "resume") == "resumo"


async def test_deepseek_tool_calls(mock_http):
    """Tool calls arrive in pieces; the reasoning goes back with them."""
    lines = [
        'data: {"choices":[{"delta":{"reasoning_content":"preciso de procurar"}}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"t1","function":'
        '{"name":"search_","arguments":"{\\"query\\""}}]}}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":'
        '{"name":"history","arguments":": \\"x\\"}"}}]}}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":1,"id":"t2","function":'
        '{"name":"remember","arguments":"{partido"}}]}}]}',
        "data: [DONE]",
    ]
    sent = mock_http(lambda r: httpx.Response(200, text="\n".join(lines)))
    s = Settings(chat_provider="deepseek", deepseek_api_key=SecretStr("k"))
    info: dict = {}
    tools = [{"name": "search_history", "description": "d", "parameters": {"type": "object"}}]
    history = [
        {"role": "user", "text": "olá"},
        {"role": "model", "text": "", "reasoning": "r",
         "tool_calls": [{"id": "a", "name": "remember", "args": {"fact": "f"}}]},
        {"role": "tool", "id": "a", "name": "remember", "result": {"saved": "f"}},
    ]  # fmt: skip
    pieces = [
        p async for p in runtime.stream_answer(s, "deepseek-flash", "p", history, info, tools)
    ]
    assert pieces == []
    assert info["tool_calls"] == [
        {"id": "t1", "name": "search_history", "args": {"query": "x"}},
        {"id": "t2", "name": "remember", "args": {"_invalid": "{partido"}},
    ]
    assert info["reasoning"] == "preciso de procurar"
    body = sent["body"]
    assert body["tools"][0] == {"type": "function", "function": tools[0]}
    assistant, tool = body["messages"][2], body["messages"][3]
    assert assistant["reasoning_content"] == "r" and assistant["content"] is None
    assert assistant["tool_calls"][0]["function"]["arguments"] == '{"fact": "f"}'
    assert tool == {"role": "tool", "tool_call_id": "a", "content": '{"saved": "f"}'}


async def test_gemini_tools_and_signatures(monkeypatch):
    import base64

    from google.genai import errors

    seen: list = []

    def chunk(parts):
        return SimpleNamespace(
            candidates=[
                SimpleNamespace(grounding_metadata=None, content=SimpleNamespace(parts=parts))
            ],
            usage_metadata=None,
        )

    async def chunks():
        fc = SimpleNamespace(id=None, name="remember", args={"fact": "f"})
        yield chunk([SimpleNamespace(text="hmm", thought=True, function_call=None)])
        yield chunk([SimpleNamespace(text=None, thought=False, function_call=fc,
                                     thought_signature=b"sig")])  # fmt: skip

    class Models:
        async def generate_content_stream(self, model, contents, config):
            seen.append((contents, config))
            if len(seen) == 1:  # search + our tools refused
                raise errors.ClientError(400, {"error": {"message": "no"}})
            return chunks()

    monkeypatch.setattr(
        gemini, "client", lambda key: SimpleNamespace(aio=SimpleNamespace(models=Models()))
    )
    s = Settings(chat_provider="gemini", gemini_api_key=SecretStr("g"))
    sig = base64.b64encode(b"old").decode()
    history = [
        {"role": "user", "text": "olá"},
        {"role": "model", "text": "Vou ver",
         "tool_calls": [{"id": "a", "name": "x", "args": {}, "signature": sig},
                        {"id": "b", "name": "y", "args": {}}]},
        {"role": "tool", "id": "a", "name": "x", "result": {"ok": 1}},
        {"role": "tool", "id": "b", "name": "y", "result": {"ok": 2}},
    ]  # fmt: skip
    tools = [{"name": "remember", "description": "d", "parameters": {"type": "object"}}]
    info: dict = {}
    pieces = [
        p async for p in runtime.stream_answer(s, "gemini-3.8-flash", "p", history, info, tools)
    ]
    assert pieces == []  # thoughts are not shown
    [c] = info["tool_calls"]
    assert c["name"] == "remember" and c["signature"] == base64.b64encode(b"sig").decode()
    contents, config = seen[-1]
    assert len(config.tools) == 1  # without search, the second time
    assert [len(x.parts) for x in contents] == [1, 3, 2]  # the two results go together
    assert contents[1].parts[1].thought_signature == b"old"

    seen.clear()

    class Fails(Models):
        async def generate_content_stream(self, model, contents, config):
            raise errors.ClientError(403, {"error": {"message": "no"}})

    monkeypatch.setattr(
        gemini, "client", lambda key: SimpleNamespace(aio=SimpleNamespace(models=Fails()))
    )
    with pytest.raises(errors.ClientError):
        [p async for p in runtime.stream_answer(s, "gemini-3.8-flash", "p", history, {}, tools)]


async def test_embeddings(monkeypatch):
    class Models:
        async def embed_content(self, model, contents, config):
            if contents == ["falha"]:
                raise RuntimeError("quota")
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2])])

    monkeypatch.setattr(
        gemini, "client", lambda key: SimpleNamespace(aio=SimpleNamespace(models=Models()))
    )
    assert await runtime.embed(Settings(gemini_api_key=SecretStr("g")), "olá") == [0.1, 0.2]
    assert await runtime.embed(Settings(gemini_api_key=SecretStr("g")), "falha") is None
    assert await runtime.embed(Settings(gemini_api_key=None), "olá") is None


def test_models_per_conversation():
    from src.agents.providers import provider_of, resolve_model

    s = Settings(chat_provider="gemini", gemini_api_key=SecretStr("g"), deepseek_api_key=None)
    assert resolve_model(s, "deepseek-flash") == s.chat_model  # no key for it
    assert resolve_model(s, "gemini-3.8-flash") == "gemini-3.8-flash"
    assert resolve_model(s, None) == s.chat_model
    assert provider_of(s, s.deepseek_model) == "deepseek"
    assert provider_of(s, "desconhecido") == "gemini"
    assert missing_key(s, "deepseek-flash") == "DEEPSEEK_API_KEY"


def test_context_with_rules_and_facts():
    system, _ = build_chat_context(
        user_name="Ana",
        summary="",
        recent=[said("user", "olá")],
        budget_chars=1000,
        persona="És o BAIO.",
        rules="Nunca dês conselhos de investimento.",
        facts=["Trabalha na DSI"],
    )
    assert system.startswith("És o BAIO.")
    assert "Nunca dês conselhos" in system and "- Trabalha na DSI" in system
