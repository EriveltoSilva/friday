"""GET    /chats?project_id=           my conversations, most recent first
GET    /chats/models                the models (only the one in use is available, for now)
POST   /chats          {title?, project_id?}
GET    /chats/{id}
PATCH  /chats/{id}     {title?, pinned?, project_id?}
DELETE /chats/{id}                  messages and all
GET    /chats/{id}/messages         in order
POST   /chats/{id}/messages {content}
       ask: the answer streams back as server-sent events (delta, done, error)
       (409 while the previous question is still being answered)
POST   /chats/{id}/voice    {user, assistant}
       save a turn of a voice conversation (its transcription) -> {messages, title}
"""

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from src.chats.schemas import (
    ChatModelResponse,
    ChatQuery,
    ChatResponse,
    CreateChatRequest,
    MessageResponse,
    PatchChatRequest,
    SaveVoiceTurnRequest,
    SendMessageRequest,
    VoiceTurnResponse,
)
from src.chats.services import ChatService, fold_old_messages, get_chat_service
from src.core.config import SettingsDep
from src.core.security import CurrentUser

router = APIRouter(prefix="/chats", tags=["chats"])
Service = Annotated[ChatService, Depends(get_chat_service)]

# no-transform: proxies (Next, nginx) must not gzip it, or the pieces arrive all at once
SSE_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@router.get("")
async def list_chats(
    user: CurrentUser, service: Service, query: Annotated[ChatQuery, Query()]
) -> list[ChatResponse]:
    return await service.list_chats(user, query)


@router.get("/models")
async def list_models(user: CurrentUser, service: Service) -> list[ChatModelResponse]:
    return service.list_models()


@router.post("", status_code=201)
async def create_chat(body: CreateChatRequest, user: CurrentUser, service: Service) -> ChatResponse:
    return await service.create_chat(user, body)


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


@router.get("/{chat_id}/messages")
async def list_messages(
    chat_id: uuid.UUID, user: CurrentUser, service: Service
) -> list[MessageResponse]:
    return await service.list_messages(user, chat_id)


@router.post("/{chat_id}/messages")
async def send_message(
    chat_id: uuid.UUID,
    body: SendMessageRequest,
    user: CurrentUser,
    service: Service,
    settings: SettingsDep,
) -> StreamingResponse:
    events = await service.ask(user, chat_id, body)
    return StreamingResponse(
        (sse(e) async for e in events),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
        background=BackgroundTask(fold_old_messages, chat_id, settings),
    )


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
