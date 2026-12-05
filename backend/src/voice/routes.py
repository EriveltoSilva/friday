"""POST /voice/token                 the stage's token (its tools, its persona)
POST /voice/web-token {chat_id?}   the web app's token (login required)
POST /voice/tools {name, args, chat_id?}   run a tool the web voice asked for -> {result}
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from src.core.security import CurrentUser
from src.voice.schemas import (
    CreateWebTokenRequest,
    RunVoiceToolRequest,
    VoiceTokenResponse,
    VoiceToolResponse,
)
from src.voice.services import VoiceService, get_voice_service

router = APIRouter(prefix="/voice", tags=["voice"])
Service = Annotated[VoiceService, Depends(get_voice_service)]


@router.post("/token")
async def create_stage_token(service: Service) -> VoiceTokenResponse:
    return await service.stage_token()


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
