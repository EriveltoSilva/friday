"""Conversations with the assistant, in text.

GET    /chats                       my conversations, most recent first
GET    /chats/models                the models (only the one in use is available, for now)
POST   /chats          {title?}     start one
GET    /chats/{id}                  one
PATCH  /chats/{id}     {title?, pinned?}   rename it, pin it to the top
DELETE /chats/{id}                  delete it, messages and all
GET    /chats/{id}/messages         its messages, in order
POST   /chats/{id}/messages {content}
       ask: the answer streams back as server-sent events
         data: {"type": "delta", "text": "..."}       a piece of the answer
         data: {"type": "done", "message": {...}, "title": "..."}
         data: {"type": "error", "detail": "..."}
       (409 while the previous question is still being answered)
POST   /chats/{id}/voice    {user, assistant}
       save a turn of a voice conversation (its transcription) -> {messages, title}

Context is managed here, not by the browser: each question goes to Gemini
with the persona, who is asking, a summary of the old part of the
conversation and as many recent messages as fit `chat_context_chars`.
When a conversation grows past `chat_fold_after` unsummarised messages,
the oldest are folded into the summary (after the answer, in the
background), keeping the last `chat_keep_recent` word for word.
Who answers: Gemini (answers can search the web, Google Search grounding;
the pages used are kept with the message) or, while developing, DeepSeek
(`chat_provider`; "auto" picks DeepSeek when DEEPSEEK_API_KEY is set).
"""

import datetime as dt
import json
import logging
import time
import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import StreamingResponse
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from assistant.auth import CurrentUser
from assistant.config import Settings, get_settings
from assistant.db import Chat, Message, User, get_db, get_sessionmaker

router = APIRouter(prefix="/chats", tags=["chats"])
log = logging.getLogger("assistant.chat")

DEFAULT_TITLE = "Nova conversa"
PERSONA = """És o Jarvis, o assistente virtual da organização: educado, preciso e profissional, \
inspirado no Jarvis dos filmes do Homem de Ferro.
- Responde na língua da última pergunta do utilizador; por omissão, português de Portugal.
- Sê breve no trivial (cumprimentos, agradecimentos, despedidas): vai direto ao ponto.
- Em temas técnicos, profundos ou conceituais, desenvolve com detalhe, rigor e exemplos.
- Formata em markdown: títulos curtos, listas, **negrito** no essencial, tabelas para comparar, \
blocos de código com a linguagem indicada.
- Sê proativo: antecipa o passo seguinte de que o utilizador vai precisar.
- Se não souberes ou não tiveres a certeza, diz. Se a pergunta depender de informação atual \
(notícias, preços, datas), pesquisa na web e baseia-te no que encontrares."""
WEEKDAYS = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]
MONTHS = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]


# ---------------------------------------------------------------- shapes


class ChatOut(BaseModel):
    id: uuid.UUID
    title: str
    pinned: bool
    created_at: dt.datetime
    updated_at: dt.datetime


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    sources: list[dict]
    voice: bool
    model: str | None
    tokens: int | None
    ms: int | None
    created_at: dt.datetime


class NewChat(BaseModel):
    title: str | None = Field(None, max_length=200)


class ChatChange(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    pinned: bool | None = None


class Ask(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)


class VoiceTurn(BaseModel):
    user: str = Field("", max_length=50_000)  # empty when the assistant spoke unasked
    assistant: str = Field(min_length=1, max_length=100_000)


class VoiceSaved(BaseModel):
    messages: list["MessageOut"]
    title: str


def chat_out(c: Chat) -> ChatOut:
    return ChatOut(
        id=c.id, title=c.title, pinned=c.pinned, created_at=c.created_at, updated_at=c.updated_at
    )


def message_out(m: Message) -> MessageOut:
    return MessageOut(
        id=m.id,
        role=m.role,
        content=m.content,
        sources=m.sources or [],
        voice=m.voice,
        model=m.model,
        tokens=m.tokens,
        ms=m.ms,
        created_at=m.created_at,
    )


DB = Annotated[Session, Depends(get_db)]
Config = Annotated[Settings, Depends(get_settings)]


def own_chat(db: Session, user: User, chat_id: uuid.UUID) -> Chat:
    chat = db.get(Chat, chat_id)
    if not chat or chat.user_id != user.id:
        raise HTTPException(404, "conversa não encontrada")
    return chat


# ---------------------------------------------------------------- Gemini


def provider(settings: Settings) -> str:
    """Who answers: "deepseek" or "gemini" (settings.chat_provider, "auto" = DeepSeek if keyed)."""
    if settings.chat_provider == "auto":
        return "deepseek" if settings.deepseek_api_key else "gemini"
    return settings.chat_provider


def model_name(settings: Settings) -> str:
    return settings.deepseek_model if provider(settings) == "deepseek" else settings.chat_model


# The models the composer lists. Only the one answering now (model_name) is
# available: choosing per conversation comes later.
MODELS = [
    ("deepseek-flash", "DeepSeek Flash", "Rápido, para o dia a dia"),
    ("deepseek-v4-pro", "DeepSeek V4 Pro", "Mais capaz, mais lento"),
    ("gemini-3.8-flash", "Gemini 3.8 Flash", "Com pesquisa na web"),
]


class ModelOut(BaseModel):
    id: str
    name: str
    description: str
    available: bool


def has_key(settings: Settings) -> bool:
    key = settings.deepseek_api_key if provider(settings) == "deepseek" else settings.gemini_api_key
    return bool(key)


def stream_answer(
    settings: Settings, system: str, history: list[dict], info: dict
) -> Iterator[str]:
    """The answer, piece by piece, as the model writes it.

    Fills `info` as it goes: "sources" (the web pages used), "tokens" (the cost).
    """
    if provider(settings) == "deepseek":
        return deepseek_stream(settings, system, history, info)
    return gemini_stream(settings, system, history, info)


def complete(settings: Settings, prompt: str) -> str:
    """One short, plain answer (titles, summaries)."""
    if provider(settings) == "deepseek":
        return deepseek_complete(settings, prompt)
    return gemini_complete(settings, prompt)


# Gemini: answers can search the web (Google Search grounding).


@lru_cache
def _client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def gemini_stream(
    settings: Settings, system: str, history: list[dict], info: dict
) -> Iterator[str]:
    client = _client(settings.gemini_api_key.get_secret_value())
    contents = [types.Content(role=m["role"], parts=[types.Part(text=m["text"])]) for m in history]
    config = types.GenerateContentConfig(
        system_instruction=system,
        tools=[types.Tool(google_search=types.GoogleSearch())],
    )
    sources = info.setdefault("sources", [])
    for chunk in client.models.generate_content_stream(
        model=settings.chat_model, contents=contents, config=config
    ):
        cand = chunk.candidates[0] if chunk.candidates else None
        meta = cand.grounding_metadata if cand else None
        for g in (meta.grounding_chunks or []) if meta else []:
            if g.web and g.web.uri and not any(s["url"] == g.web.uri for s in sources):
                sources.append({"title": g.web.title or g.web.uri, "url": g.web.uri})
        if chunk.usage_metadata and chunk.usage_metadata.total_token_count:
            info["tokens"] = chunk.usage_metadata.total_token_count
        yield chunk.text or ""


def gemini_complete(settings: Settings, prompt: str) -> str:
    client = _client(settings.gemini_api_key.get_secret_value())
    return (
        client.models.generate_content(model=settings.chat_model, contents=prompt).text or ""
    ).strip()


# DeepSeek: the OpenAI-style chat API, over plain HTTP. No web search. The model
# reasons first (reasoning_content, not shown) and then writes the answer (content).


def _deepseek_request(settings: Settings, messages: list[dict], stream: bool) -> dict:
    body = {"model": settings.deepseek_model, "messages": messages, "stream": stream}
    if stream:
        body["stream_options"] = {"include_usage": True}
    return {
        "url": f"{settings.deepseek_url.rstrip('/')}/chat/completions",
        "json": body,
        "headers": {"Authorization": f"Bearer {settings.deepseek_api_key.get_secret_value()}"},
        "timeout": httpx.Timeout(30, read=300),
    }


def deepseek_stream(
    settings: Settings, system: str, history: list[dict], info: dict
) -> Iterator[str]:
    messages = [{"role": "system", "content": system}] + [
        {"role": "user" if m["role"] == "user" else "assistant", "content": m["text"]}
        for m in history
    ]
    with httpx.stream("POST", **_deepseek_request(settings, messages, stream=True)) as r:
        if r.is_error:
            r.read()
            r.raise_for_status()
        for line in r.iter_lines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            chunk = json.loads(line[6:])
            if chunk.get("usage"):
                info["tokens"] = chunk["usage"].get("total_tokens")
            for choice in chunk.get("choices") or []:
                if text := (choice.get("delta") or {}).get("content"):
                    yield text


def deepseek_complete(settings: Settings, prompt: str) -> str:
    messages = [{"role": "user", "content": prompt}]
    r = httpx.post(**_deepseek_request(settings, messages, stream=False))
    r.raise_for_status()
    return (r.json()["choices"][0]["message"].get("content") or "").strip()


# ---------------------------------------------------------------- context


def today_pt() -> str:
    d = dt.datetime.now()
    return f"{WEEKDAYS[d.weekday()]}, {d.day} de {MONTHS[d.month - 1]} de {d.year}"


def build_context(
    chat: Chat, user: User, settings: Settings, db: Session
) -> tuple[str, list[dict]]:
    """The system instruction and the messages Gemini gets for the next answer."""
    messages = db.scalars(
        select(Message).where(Message.chat_id == chat.id).order_by(Message.seq)
    ).all()
    recent = messages[chat.summarized :]
    keep: list[Message] = []
    total = 0
    for m in reversed(recent):  # newest first, until the budget is spent (the question always goes)
        total += len(m.content)
        if keep and total > settings.chat_context_chars:
            break
        keep.append(m)
    keep.reverse()
    while keep and keep[0].role != "user":  # a conversation starts with the user
        keep.pop(0)

    system = f"{PERSONA}\n\nEstás a falar com {user.full_name}. Hoje é {today_pt()}."
    if chat.summary:
        system += f"\n\n## O que foi falado antes nesta conversa (resumo)\n{chat.summary}"
    if len(keep) < len(recent):
        system += "\n\n(Algumas mensagens intermédias foram omitidas por serem longas.)"
    history = [{"role": "user" if m.role == "user" else "model", "text": m.content} for m in keep]
    return system, history


def voice_context(chat: Chat, db: Session, limit: int = 8000) -> str:
    """The conversation so far, for a voice session started inside it."""
    messages = db.scalars(
        select(Message).where(Message.chat_id == chat.id).order_by(Message.seq)
    ).all()
    lines: list[str] = []
    total = 0
    for m in reversed(messages[chat.summarized :]):
        line = f"{'Utilizador' if m.role == 'user' else 'Tu'}: {m.content[:2000]}"
        total += len(line)
        if total > limit:
            break
        lines.append(line)
    text = ""
    if chat.summary:
        text += f"Resumo do início:\n{chat.summary}\n\n"
    if lines:
        text += "Últimas mensagens:\n" + "\n\n".join(reversed(lines))
    return text


def make_title(settings: Settings, question: str, answer: str) -> str:
    try:
        title = complete(
            settings,
            "Dá um título curto (no máximo 6 palavras, sem aspas nem ponto final), em português "
            "de Portugal, para esta conversa.\n\n"
            f"Pergunta: {question[:2000]}\n\nResposta: {answer[:2000]}",
        )
    except Exception:
        log.exception("título")
        title = ""
    title = title.strip().strip("\"'«»*#").strip()
    return (title or question.strip().splitlines()[0])[:80] or DEFAULT_TITLE


def fold_old_messages(chat_id: uuid.UUID, settings: Settings) -> None:
    """Long conversation: fold its oldest unsummarised messages into the summary."""
    try:
        with get_sessionmaker()() as db:
            chat = db.get(Chat, chat_id)
            if not chat:
                return
            messages = db.scalars(
                select(Message).where(Message.chat_id == chat_id).order_by(Message.seq)
            ).all()
            if len(messages) - chat.summarized <= settings.chat_fold_after:
                return
            fold = messages[chat.summarized : len(messages) - settings.chat_keep_recent]
            transcript = "\n\n".join(
                f"{'Utilizador' if m.role == 'user' else 'Assistente'}: {m.content[:4000]}"
                for m in fold
            )
            summary = complete(
                settings,
                "Atualiza o resumo desta conversa entre um utilizador e o seu assistente. Mantém "
                "factos, decisões, pedidos em aberto, nomes e números importantes; corta o resto. "
                "Escreve em português de Portugal, em tópicos, no máximo ~400 palavras.\n\n"
                f"Resumo até agora:\n{chat.summary or '(vazio)'}\n\n"
                f"Mensagens novas a incluir:\n{transcript}",
            )
            if summary:
                chat.summary = summary
                chat.summarized += len(fold)
                db.commit()
    except Exception:
        log.exception("resumo da conversa %s", chat_id)


def model_error(e: Exception) -> str:
    """What the user sees when Gemini fails: short, no raw JSON (the log has it all)."""
    code = getattr(e, "code", None) or getattr(getattr(e, "response", None), "status_code", None)
    if code == 429:
        return "O modelo está sem quota neste momento (429). Tenta daqui a pouco."
    if code in (500, 502, 503, 504):
        return f"O modelo está indisponível ({code}). Tenta daqui a pouco."
    message = str(getattr(e, "message", None) or e).splitlines()[0][:200]
    return f"O modelo falhou{f' ({code})' if code else ''}: {message}"


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


# ---------------------------------------------------------------- routes


@router.get("")
def list_chats(user: CurrentUser, db: DB) -> list[ChatOut]:
    chats = db.scalars(
        select(Chat).where(Chat.user_id == user.id).order_by(Chat.updated_at.desc())
    ).all()
    return [chat_out(c) for c in chats]


@router.get("/models")
def list_models(user: CurrentUser, settings: Config) -> list[ModelOut]:
    active = model_name(settings)
    models = [ModelOut(id=i, name=n, description=d, available=i == active) for i, n, d in MODELS]
    if not any(m.available for m in models):
        models.insert(0, ModelOut(id=active, name=active, description="", available=True))
    return sorted(models, key=lambda m: not m.available)


@router.post("", status_code=201)
def create_chat(body: NewChat, user: CurrentUser, db: DB) -> ChatOut:
    chat = Chat(user_id=user.id, title=(body.title or DEFAULT_TITLE).strip() or DEFAULT_TITLE)
    db.add(chat)
    db.commit()
    return chat_out(chat)


@router.get("/{chat_id}")
def get_chat(chat_id: uuid.UUID, user: CurrentUser, db: DB) -> ChatOut:
    return chat_out(own_chat(db, user, chat_id))


@router.patch("/{chat_id}")
def change_chat(chat_id: uuid.UUID, body: ChatChange, user: CurrentUser, db: DB) -> ChatOut:
    chat = own_chat(db, user, chat_id)
    if body.title is not None:
        chat.title = body.title.strip() or chat.title
    if body.pinned is not None:
        chat.pinned = body.pinned
    db.commit()
    return chat_out(chat)


@router.delete("/{chat_id}", status_code=204)
def delete_chat(chat_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    db.delete(own_chat(db, user, chat_id))
    db.commit()


@router.get("/{chat_id}/messages")
def list_messages(chat_id: uuid.UUID, user: CurrentUser, db: DB) -> list[MessageOut]:
    chat = own_chat(db, user, chat_id)
    messages = db.scalars(
        select(Message).where(Message.chat_id == chat.id).order_by(Message.seq)
    ).all()
    return [message_out(m) for m in messages]


@router.post("/{chat_id}/voice", status_code=201)
def save_voice_turn(
    chat_id: uuid.UUID,
    body: VoiceTurn,
    user: CurrentUser,
    settings: Config,
    db: DB,
    background: BackgroundTasks,
) -> VoiceSaved:
    """A turn of a voice conversation, as the browser heard it: saved like typed messages."""
    chat = own_chat(db, user, chat_id)
    seq = (
        db.scalar(select(func.count()).select_from(Message).where(Message.chat_id == chat.id)) or 0
    )
    said, answer = body.user.strip(), body.assistant.strip()
    saved = []
    if said:
        saved.append(Message(chat_id=chat.id, seq=seq, role="user", content=said, voice=True))
    saved.append(
        Message(
            chat_id=chat.id,
            seq=seq + len(saved),
            role="assistant",
            content=answer,
            voice=True,
            model=settings.voice_model,
        )
    )
    db.add_all(saved)
    if seq == 0 and chat.title == DEFAULT_TITLE:
        chat.title = make_title(settings, said or answer, answer)
    chat.updated_at = dt.datetime.now(dt.UTC)
    try:
        db.commit()
    except IntegrityError as e:
        raise HTTPException(409, "a conversa mudou entretanto; tenta outra vez") from e
    background.add_task(fold_old_messages, chat.id, settings)
    return VoiceSaved(messages=[message_out(m) for m in saved], title=chat.title)


@router.post("/{chat_id}/messages")
def ask(
    chat_id: uuid.UUID, body: Ask, user: CurrentUser, settings: Config, db: DB
) -> StreamingResponse:
    chat = own_chat(db, user, chat_id)
    if not has_key(settings):
        key = "DEEPSEEK_API_KEY" if provider(settings) == "deepseek" else "GEMINI_API_KEY"
        raise HTTPException(501, f"falta a {key} no backend/.env")
    seq = (
        db.scalar(select(func.count()).select_from(Message).where(Message.chat_id == chat.id)) or 0
    )
    question = body.content.strip()
    db.add(Message(chat_id=chat.id, seq=seq, role="user", content=question))
    chat.updated_at = dt.datetime.now(dt.UTC)
    try:
        db.commit()
    except IntegrityError as e:  # another question took this place a moment ago
        raise HTTPException(409, "ainda estou a responder à pergunta anterior") from e
    system, history = build_context(chat, user, settings, db)
    first = seq == 0 and chat.title == DEFAULT_TITLE

    def events() -> Iterator[str]:
        text, info, start = "", {}, time.monotonic()
        try:
            for piece in stream_answer(settings, system, history, info):
                if piece:
                    text += piece
                    yield sse({"type": "delta", "text": piece})
        except Exception as e:
            log.exception("resposta")
            yield sse({"type": "error", "detail": model_error(e)})
            if not text:
                return
        # saved with a session of its own: the request's is closed while this streams
        with get_sessionmaker()() as s:
            c = s.get(Chat, chat_id)
            if not c:
                return
            msg = Message(
                chat_id=chat_id,
                seq=seq + 1,
                role="assistant",
                content=text,
                sources=info.get("sources", []),
                model=model_name(settings),
                tokens=info.get("tokens"),
                ms=round((time.monotonic() - start) * 1000),
            )
            s.add(msg)
            if first:
                c.title = make_title(settings, question, text)
            c.updated_at = dt.datetime.now(dt.UTC)
            s.commit()
            yield sse({"type": "done", "message": message_out(msg).model_dump(), "title": c.title})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        # no-transform: proxies (Next, nginx) must not gzip it, or the pieces arrive all at once
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        background=BackgroundTask(fold_old_messages, chat_id, settings),
    )
