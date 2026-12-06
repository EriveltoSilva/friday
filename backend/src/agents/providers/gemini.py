"""Gemini: answers can search the web (Google Search grounding) and call our tools."""

import base64
import uuid
from collections.abc import AsyncIterator
from functools import lru_cache

from google import genai
from google.genai import errors, types

from src.core.config import Settings

EMBEDDING_DIM = 768


@lru_cache
def client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def _client(settings: Settings) -> genai.Client:
    assert settings.gemini_api_key  # checked before the agent runs
    return client(settings.gemini_api_key.get_secret_value())


def _contents(history: list[dict]) -> list[types.Content]:
    """Our neutral history (providers/__init__.py) in Gemini's shape."""
    out: list[types.Content] = []
    for m in history:
        if m["role"] == "tool":
            part = types.Part(
                function_response=types.FunctionResponse(
                    id=m.get("id"), name=m["name"], response=m["result"]
                )
            )
            last = out[-1] if out else None
            if last and last.role == "user" and last.parts and last.parts[0].function_response:
                last.parts.append(part)  # the results of one round go together
            else:
                out.append(types.Content(role="user", parts=[part]))
        elif m.get("tool_calls"):
            parts = [types.Part(text=m["text"])] if m.get("text") else []
            for c in m["tool_calls"]:
                signature = c.get("signature")
                parts.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            id=c["id"], name=c["name"], args=c["args"]
                        ),
                        # Gemini 3 wants its own signature back with each call it made
                        thought_signature=base64.b64decode(signature) if signature else None,
                    )
                )
            out.append(types.Content(role="model", parts=parts))
        else:
            out.append(types.Content(role=m["role"], parts=[types.Part(text=m["text"])]))
    return out


def _tools(tools: list[dict] | None, search: bool) -> list[types.Tool]:
    out = []
    if tools:
        out.append(
            types.Tool(
                function_declarations=[
                    types.FunctionDeclaration(
                        name=t["name"],
                        description=t["description"],
                        parameters_json_schema=t["parameters"],
                    )
                    for t in tools
                ]
            )
        )
    if search:
        out.append(types.Tool(google_search=types.GoogleSearch()))
    return out


async def _open(
    settings: Settings, model: str, system: str, history: list[dict], tools: list[dict] | None
):
    """The stream, with web search; without it if the model refuses search + our tools."""
    contents = _contents(history)
    for search in (True, False):
        config = types.GenerateContentConfig(system_instruction=system, tools=_tools(tools, search))
        try:
            return await _client(settings).aio.models.generate_content_stream(
                model=model, contents=contents, config=config
            )
        except errors.ClientError as e:
            if not (search and tools and e.code == 400):
                raise
    raise AssertionError("unreachable")  # pragma: no cover


async def stream(
    settings: Settings,
    model: str,
    system: str,
    history: list[dict],
    info: dict,
    tools: list[dict] | None = None,
) -> AsyncIterator[str]:
    sources = info.setdefault("sources", [])
    calls = info.setdefault("tool_calls", [])
    async for chunk in await _open(settings, model, system, history, tools):
        cand = chunk.candidates[0] if chunk.candidates else None
        meta = cand.grounding_metadata if cand else None
        for g in (meta.grounding_chunks or []) if meta else []:
            if g.web and g.web.uri and not any(s["url"] == g.web.uri for s in sources):
                sources.append({"title": g.web.title or g.web.uri, "url": g.web.uri})
        if chunk.usage_metadata and chunk.usage_metadata.total_token_count:
            _usage(info, chunk.usage_metadata)
        parts = cand.content.parts if cand and cand.content and cand.content.parts else []
        for part in parts:
            if part.function_call:
                fc = part.function_call
                calls.append(
                    {
                        "id": fc.id or uuid.uuid4().hex,
                        "name": fc.name or "",
                        "args": dict(fc.args or {}),
                        "signature": base64.b64encode(part.thought_signature).decode()
                        if part.thought_signature
                        else None,
                    }
                )
            elif part.text and not part.thought:
                yield part.text


def _usage(info: dict, meta) -> None:
    total, prompt = meta.total_token_count or 0, getattr(meta, "prompt_token_count", 0) or 0
    info.update(tokens=total, tokens_in=prompt, tokens_out=total - prompt)


async def complete(settings: Settings, prompt: str, info: dict | None = None) -> str:
    response = await _client(settings).aio.models.generate_content(
        model=settings.chat_model, contents=prompt
    )
    if info is not None and getattr(response, "usage_metadata", None):
        _usage(info, response.usage_metadata)
    return (response.text or "").strip()


async def transcribe(settings: Settings, audio: bytes, mime: str) -> str:
    """A voice note, word for word (the channels: Telegram, WhatsApp...)."""
    model = settings.chat_model if settings.chat_model.startswith("gemini") else "gemini-2.5-flash"
    response = await _client(settings).aio.models.generate_content(
        model=model,
        contents=[
            types.Part.from_bytes(data=audio, mime_type=mime),
            "Transcreve esta nota de voz palavra por palavra, na língua em que foi dita. "
            "Responde só com a transcrição; se não se ouvir ninguém, responde vazio.",
        ],
    )
    return (response.text or "").strip()


async def search(settings: Settings, query: str) -> tuple[str, list[dict]]:
    """A web search for any model's agent: Gemini with Google Search answers, with sources."""
    response = await _client(settings).aio.models.generate_content(
        model=settings.chat_model,
        contents=f"Pesquisa na web e responde com os factos encontrados, curto: {query}",
        config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]),
    )
    sources: list[dict] = []
    cand = response.candidates[0] if response.candidates else None
    meta = cand.grounding_metadata if cand else None
    for g in (meta.grounding_chunks or []) if meta else []:
        if g.web and g.web.uri and not any(s["url"] == g.web.uri for s in sources):
            sources.append({"title": g.web.title or g.web.uri, "url": g.web.uri})
    return (response.text or "").strip(), sources


async def embed(settings: Settings, texts: list[str]) -> list[list[float]]:
    response = await _client(settings).aio.models.embed_content(
        model=settings.embedding_model,
        contents=texts,
        config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIM),
    )
    return [list(e.values or []) for e in response.embeddings or []]
