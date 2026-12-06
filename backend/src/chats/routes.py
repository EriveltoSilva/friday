"""GET    /chats?project_id=           my conversations, most recent first
GET    /chats/models                the models a conversation can use
GET    /chats/engines               the agents for complex tasks: on my PC, on the server
POST   /chats          {title?, project_id?, model?}
GET    /chats/{id}                  with `pending` when a tool waits for confirmation
PATCH  /chats/{id}     {title?, pinned?, project_id?, model?}
DELETE /chats/{id}                  messages and all
GET    /chats/{id}/messages         in order
GET    /chats/{id}/files            what the agent wrote in its work folder (a project's: shared)
GET    /chats/{id}/files/{path}     one of them (download)
POST   /chats/{id}/messages {content, if_busy?}   ask
POST   /chats/{id}/retry    {if_busy?}            answer the last question again
POST   /chats/{id}/tool-calls/{call_id}/confirm {approve}   yes or no to an irreversible tool
       ...these three stream server-sent events: delta, tool, confirm, error, done
POST   /chats/{id}/messages/{message_id}/rating {rating: -1|0|1}   👍/👎 on an answer
POST   /chats/{id}/cancel           stop the agent (what it wrote so far is kept)
POST   /chats/{id}/voice    {user, assistant}
       save a turn of a voice conversation (its transcription) -> {messages, title}
POST   /chats/{id}/voice/end {started_at?}   the call ended: a memory pass over its turns
POST   /chats/intro                 the welcome chat (four questions that start the memory)
"""

import asyncio
import contextlib
import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from src.chats.schemas import (
    ChatModelResponse,
    ChatQuery,
    ChatResponse,
    ConfirmToolCallRequest,
    CreateChatRequest,
    EndVoiceCallRequest,
    EnginesResponse,
    MessageResponse,
    PatchChatRequest,
    RateMessageRequest,
    RetryAnswerRequest,
    SaveVoiceTurnRequest,
    SendMessageRequest,
    VoiceTurnResponse,
    WorkspaceFileSummary,
)
from src.chats.services.answer_services import AnswerService, get_answer_service
from src.chats.services.chat_services import (
    ChatService,
    fold_old_messages,
    get_chat_service,
    learn_from_call,
)
from src.core.config import SettingsDep
from src.core.security import CurrentUser

router = APIRouter(prefix="/chats", tags=["chats"])
Service = Annotated[ChatService, Depends(get_chat_service)]
Answers = Annotated[AnswerService, Depends(get_answer_service)]

# no-transform: proxies (Next, nginx) must not gzip it, or the pieces arrive all at once
SSE_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


PING_S = 10.0  # proxies (Next's /api, nginx) close a response that is silent for ~30 s
PING = ": ping\n\n"  # an SSE comment: the browser ignores it


async def with_pings(events: AsyncIterator[dict], every: float = PING_S) -> AsyncIterator[str]:
    """The events as SSE, and a ping whenever none came for `every` seconds: while the
    model writes a long tool call (a whole page) or a tool runs, nothing else is sent."""
    items = aiter(events)
    nxt = asyncio.ensure_future(anext(items))
    try:
        while True:
            done, _ = await asyncio.wait({nxt}, timeout=every)
            if not done:
                yield PING
                continue
            try:
                event = nxt.result()
            except StopAsyncIteration:
                return
            yield sse(event)
            nxt = asyncio.ensure_future(anext(items))
    finally:
        if not nxt.done():  # the browser left: stop the answer as before
            nxt.cancel()
            with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                await nxt


def stream(events: AsyncIterator[dict], answers: AnswerService) -> StreamingResponse:
    return StreamingResponse(
        with_pings(events),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
        background=BackgroundTask(answers.after_answer),
    )


@router.get("")
async def list_chats(
    user: CurrentUser, service: Service, query: Annotated[ChatQuery, Query()]
) -> list[ChatResponse]:
    return await service.list_chats(user, query)


@router.get("/models")
async def list_models(user: CurrentUser, service: Service) -> list[ChatModelResponse]:
    return await service.list_models()


@router.get("/engines")
async def list_engines(user: CurrentUser, service: Service) -> EnginesResponse:
    return await service.list_engines(user)


@router.post("", status_code=201)
async def create_chat(body: CreateChatRequest, user: CurrentUser, service: Service) -> ChatResponse:
    return await service.create_chat(user, body)


@router.post("/intro", status_code=201)
async def start_intro(user: CurrentUser, service: Service) -> ChatResponse:
    return await service.start_intro(user)


@router.get("/{chat_id}")
async def get_chat(chat_id: uuid.UUID, user: CurrentUser, service: Service) -> ChatResponse:
    return await service.get_chat(user, chat_id)


@router.patch("/{chat_id}")
async def patch_chat(
    chat_id: uuid.UUID, body: PatchChatRequest, user: CurrentUser, service: Service
) -> ChatResponse:
    return await service.patch_chat(user, chat_id, body)


@router.delete("/{chat_id}", status_code=204)
async def delete_chat(chat_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.delete_chat(user, chat_id)


@router.get("/{chat_id}/files")
async def list_files(
    chat_id: uuid.UUID, user: CurrentUser, service: Service
) -> list[WorkspaceFileSummary]:
    return await service.files(user, chat_id)


@router.get("/{chat_id}/files/{path:path}")
async def get_file(
    chat_id: uuid.UUID, path: str, user: CurrentUser, service: Service
) -> FileResponse:
    file = await service.file(user, chat_id, path)
    return FileResponse(file, filename=file.name)  # a download, never shown as a page here


@router.get("/{chat_id}/messages")
async def list_messages(
    chat_id: uuid.UUID, user: CurrentUser, service: Service
) -> list[MessageResponse]:
    return await service.list_messages(user, chat_id)


@router.post("/{chat_id}/messages/{message_id}/rating")
async def rate_message(
    chat_id: uuid.UUID,
    message_id: uuid.UUID,
    body: RateMessageRequest,
    user: CurrentUser,
    service: Service,
) -> MessageResponse:
    return await service.rate(user, chat_id, message_id, body)


@router.post("/{chat_id}/messages")
async def send_message(
    chat_id: uuid.UUID, body: SendMessageRequest, user: CurrentUser, answers: Answers
) -> StreamingResponse:
    return stream(await answers.ask(user, chat_id, body), answers)


@router.post("/{chat_id}/retry")
async def retry_answer(
    chat_id: uuid.UUID,
    user: CurrentUser,
    answers: Answers,
    body: RetryAnswerRequest | None = None,
) -> StreamingResponse:
    return stream(await answers.retry(user, chat_id, body or RetryAnswerRequest()), answers)


@router.post("/{chat_id}/tool-calls/{call_id}/confirm")
async def confirm_tool_call(
    chat_id: uuid.UUID,
    call_id: uuid.UUID,
    body: ConfirmToolCallRequest,
    user: CurrentUser,
    answers: Answers,
) -> StreamingResponse:
    return stream(await answers.confirm(user, chat_id, call_id, body), answers)


@router.post("/{chat_id}/cancel", status_code=204)
async def cancel(chat_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.cancel(user, chat_id)


@router.post("/{chat_id}/voice", status_code=201)
async def save_voice_turn(
    chat_id: uuid.UUID,
    body: SaveVoiceTurnRequest,
    user: CurrentUser,
    service: Service,
    settings: SettingsDep,
    background: BackgroundTasks,
) -> VoiceTurnResponse:
    saved = await service.save_voice_turn(user, chat_id, body)
    background.add_task(fold_old_messages, chat_id, settings)
    return saved


@router.post("/{chat_id}/voice/end", status_code=202)
async def end_voice_call(
    chat_id: uuid.UUID,
    user: CurrentUser,
    service: Service,
    settings: SettingsDep,
    background: BackgroundTasks,
    body: EndVoiceCallRequest | None = None,
) -> None:
    owner = await service.end_voice_call(user, chat_id)
    started = body.started_at if body else None
    background.add_task(learn_from_call, settings, owner, chat_id, started)
