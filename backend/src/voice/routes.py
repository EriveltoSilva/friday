"""POST /voice/token                 the stage's token (its tools, its persona; login required)
POST /voice/web-token {chat_id?}   the web app's token (login required)
GET  /voice/voices                 the Live voices a user can choose (their settings)
POST /voice/tools {name, args, chat_id?}   run a tool the web voice asked for -> {result}

The classic voice (no Google; optional, `uv sync --extra voice`):
POST /voice/transcribe   body: a 16 kHz mono WAV (<= 60 s) -> {text, seconds}
POST /voice/speak {text}  -> audio/wav
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from src.core.security import CurrentUser
from src.voice.schemas import (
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
async def create_stage_token(user: CurrentUser, service: Service) -> VoiceTokenResponse:
    return await service.stage_token(user)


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


@router.post("/transcribe")
async def transcribe(request: Request, _: CurrentUser, service: Service) -> TranscriptionResponse:
    return await service.transcribe(await request.body())


@router.post("/speak", response_class=Response)
async def speak(body: SpeakRequest, _: CurrentUser, service: Service) -> Response:
    return Response(await service.speak(body), media_type="audio/wav")
