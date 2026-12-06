"""POST /voice/web-token {chat_id?}   the web app's token (login required)
GET  /voice/voices                 the Live voices a user can choose (their settings)
POST /voice/token {chat_id?}       the stage's token (login required)
POST /voice/tools {name, args, chat_id?, heard?}   run a tool a voice asked for -> {result}
POST /voice/confirm/{call_id} {approve, chat_id?}  Aprovo / Nego on the screen -> {result}

The classic voice (no Google; optional, `uv sync --extra voice`):
POST /voice/transcribe   body: a 16 kHz mono WAV (<= 60 s) -> {text, seconds}
POST /voice/speak {text}  -> audio/wav
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from src.core.security import CurrentUser
from src.voice.schemas import (
    ConfirmVoiceToolRequest,
    CreateWebTokenRequest,
    LiveVoiceSummary,
    RunVoiceToolRequest,
    SpeakRequest,
    TranscriptionResponse,
    VoiceTokenResponse,
    VoiceToolResponse,
)
from src.voice.services import VoiceService, get_voice_service

router = APIRouter(prefix="/voice", tags=["voice"])
Service = Annotated[VoiceService, Depends(get_voice_service)]


@router.post("/token")
async def create_stage_token(
    user: CurrentUser, service: Service, body: CreateWebTokenRequest | None = None
) -> VoiceTokenResponse:
    return await service.stage_token(user, body.chat_id if body else None)


@router.get("/voices")
async def list_voices(_: CurrentUser, service: Service) -> list[LiveVoiceSummary]:
    return service.voices()


@router.post("/web-token")
async def create_web_token(
    user: CurrentUser, service: Service, body: CreateWebTokenRequest | None = None
) -> VoiceTokenResponse:
    return await service.web_token(user, body.chat_id if body else None)


@router.post("/tools")
async def run_voice_tool(
    body: RunVoiceToolRequest, user: CurrentUser, service: Service
) -> VoiceToolResponse:
    return await service.run_tool(user, body)


@router.post("/confirm/{call_id}")
async def confirm_voice_tool(
    call_id: uuid.UUID, body: ConfirmVoiceToolRequest, user: CurrentUser, service: Service
) -> VoiceToolResponse:
    return await service.confirm(user, call_id, body)


@router.post("/transcribe")
async def transcribe(request: Request, _: CurrentUser, service: Service) -> TranscriptionResponse:
    return await service.transcribe(await request.body())


@router.post("/speak", response_class=Response)
async def speak(body: SpeakRequest, _: CurrentUser, service: Service) -> Response:
    return Response(await service.speak(body), media_type="audio/wav")
