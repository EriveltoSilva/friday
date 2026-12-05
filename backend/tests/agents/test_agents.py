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
    pieces = [p async for p in runtime.stream_answer(s, "persona", history, info)]
    assert pieces == ["Olá", ", Ana."]
    assert info["tokens"] == 7
    assert sent["url"] == "https://api.deepseek.com/chat/completions"
    assert sent["auth"] == "Bearer k"
    assert [m["role"] for m in sent["body"]["messages"]] == ["system", "user", "assistant"]


async def test_deepseek_errors_and_complete(mock_http):
    s = Settings(chat_provider="deepseek", deepseek_api_key=SecretStr("k"))
    mock_http(lambda r: httpx.Response(429, json={"error": "quota"}))
    with pytest.raises(httpx.HTTPStatusError):
        [p async for p in runtime.stream_answer(s, "persona", [], {})]

    mock_http(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": " Título "}}]})
    )
    assert await runtime.complete(s, "dá um título") == "Título"


async def test_gemini_stream_keeps_the_sources(monkeypatch):
    def chunk(text, uri=None, tokens=None):
        web = SimpleNamespace(uri=uri, title="Página") if uri else None
        meta = SimpleNamespace(grounding_chunks=[SimpleNamespace(web=web)] if web else None)
        return SimpleNamespace(
            text=text,
            candidates=[SimpleNamespace(grounding_metadata=meta)],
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
        async for p in runtime.stream_answer(s, "persona", [{"role": "user", "text": "olá"}], info)
    ]
    assert pieces == ["Olá", ", Ana"]
    assert info == {"sources": [{"title": "Página", "url": "https://a.ao"}], "tokens": 9}
    assert await runtime.complete(s, "resume") == "resumo"
