"""The assistant's voice: Gemini Live, spoken to directly from the browser.

  browser --POST /voice/token--> here: a one-use, short-lived token
  browser ==WebSocket + token==> Gemini Live (audio both ways)

The API key never leaves this server. The token can open ONE session, within
one minute, and dies after 30. Everything that defines the assistant (model,
persona, voice, language, tools) is locked into the token here, so the browser
can't change who it talks to; it only adds the session-resumption handle when
it reconnects.
"""

import datetime as dt
import uuid

from google import genai
from google.genai import errors
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.context import conversation_so_far
from src.chats.repositories import ChatRepository
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession
from src.core.exceptions import NotConfiguredException, NotFoundException, UpstreamException
from src.identity.models import User
from src.voice import prompts
from src.voice.schemas import VoiceTokenResponse
from src.voice.tools import END_CONVERSATION, STAGE_TOOLS

SESSION_TTL = dt.timedelta(minutes=30)  # messages can flow this long on one token
START_TTL = dt.timedelta(minutes=1)  # the session must open within this


def live_config(settings: Settings, instruction: str, tools: list) -> dict:
    speech: dict = {"language_code": settings.voice_language}
    if settings.voice_name:
        speech["voice_config"] = {"prebuilt_voice_config": {"voice_name": settings.voice_name}}
    return {
        "response_modalities": ["AUDIO"],
        "speech_config": speech,
        "system_instruction": instruction,
        "tools": tools,
        "input_audio_transcription": {},
        "output_audio_transcription": {},
        # no time limit: old turns are summarised away instead of ending the session
        "context_window_compression": {"sliding_window": {}},
        # fastest first word; blocking tools need MINIMAL on gemini-4-live
        "thinking_config": {"thinking_level": "MINIMAL"},
    }


async def make_token(settings: Settings, config: dict) -> VoiceTokenResponse:
    if not settings.gemini_api_key:
        raise NotConfiguredException("falta a GEMINI_API_KEY no backend/.env")
    client = genai.Client(
        api_key=settings.gemini_api_key.get_secret_value(),
        http_options={"api_version": "v1beta"},
    )
    now = dt.datetime.now(tz=dt.UTC)
    try:
        token = await client.aio.auth_tokens.create(
            config={
                "uses": 1,
                "expire_time": now + SESSION_TTL,
                "new_session_expire_time": now + START_TTL,
                "live_connect_constraints": {"model": settings.voice_model, "config": config},
                # lock exactly what we set; the browser may still add the
                # session-resumption handle when it reconnects
                "lock_additional_fields": [],
            }
        )
    except errors.APIError as e:
        raise UpstreamException(f"Gemini recusou o token: {e.message}") from e
    return VoiceTokenResponse(
        token=token.name, model=settings.voice_model, expires=now + SESSION_TTL
    )


class VoiceService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.settings = settings
        self.chats = ChatRepository(db)

    async def stage_token(self) -> VoiceTokenResponse:
        """For the stage (desktop app): its tools to open and read files, show cards and
        drive the keyboard, carried out by the stage."""
        instruction = prompts.stage_instruction(self.settings)
        tools = [{"function_declarations": STAGE_TOOLS}]
        return await make_token(self.settings, live_config(self.settings, instruction, tools))

    async def web_token(self, user: User, chat_id: uuid.UUID | None) -> VoiceTokenResponse:
        """For the web app: no access to anyone's computer, so no stage tools; it knows
        who is talking, can search the web and, started inside a conversation, knows
        what was said in it."""
        context = ""
        if chat_id:
            chat = await self.chats.get_owned(chat_id, user.id)
            if not chat:
                raise NotFoundException("conversa não encontrada")
            messages = await self.chats.messages(chat.id)
            context = conversation_so_far(chat.summary, messages[chat.summarized :])
        instruction = prompts.web_instruction(self.settings, user.full_name, context)
        tools = [{"function_declarations": [END_CONVERSATION]}, {"google_search": {}}]
        return await make_token(self.settings, live_config(self.settings, instruction, tools))


def get_voice_service(db: DbSession, settings: SettingsDep) -> VoiceService:
    return VoiceService(db, settings)
