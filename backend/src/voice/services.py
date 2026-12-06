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

from src.agents import loop
from src.agents.context import build_chat_context, conversation_so_far
from src.agents.enums import Channel
from src.agents.memory import relevant_facts
from src.agents.prompts import voice_persona
from src.agents.repositories import PersonaRepository
from src.agents.tools import ToolContext, gemini_live_declarations, slow_tools
from src.chats.repositories import ChatRepository
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession
from src.core.exceptions import NotConfiguredException, NotFoundException, UpstreamException
from src.identity.models import User
from src.identity.repositories import SettingsRepository
from src.identity.schemas import JARVIS_VOICE, LIVE_VOICES, SettingsResponse
from src.projects.repositories import ProjectRepository
from src.skills.repositories import SkillRepository
from src.voice import local, prompts
from src.voice.schemas import (
    LiveVoiceSummary,
    RunVoiceToolRequest,
    SpeakRequest,
    TranscriptionResponse,
    VoiceTokenResponse,
    VoiceToolResponse,
)
from src.voice.tools import END_CONVERSATION, STAGE_TOOLS

SESSION_TTL = dt.timedelta(minutes=30)  # messages can flow this long on one token
START_TTL = dt.timedelta(minutes=1)  # the session must open within this


def live_config(settings: Settings, instruction: str, tools: list, voice: str = "") -> dict:
    """`voice`: the one the user chose (their settings); else the server's, else the model's."""
    speech: dict = {"language_code": settings.voice_language}
    if name := voice or settings.voice_name:
        speech["voice_config"] = {"prebuilt_voice_config": {"voice_name": name}}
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
        self.db = db
        self.settings = settings
        self.chats = ChatRepository(db)

    async def voice_of(self, user: User) -> str:
        """The Live voice the user chose in their settings ("" = the server's)."""
        if user.id is None:  # pragma: no cover - the stage tests' user, never saved
            return ""
        data = await SettingsRepository(self.db).data(user.id)
        return SettingsResponse.model_validate(data).voice_name

    async def stage_token(self, user: User) -> VoiceTokenResponse:
        """For the stage (desktop app): its tools to open and read files, show cards and
        drive the keyboard, carried out by the stage."""
        instruction = prompts.stage_instruction(self.settings)
        tools = [{"function_declarations": STAGE_TOOLS}]
        voice = await self.voice_of(user)
        return await make_token(
            self.settings, live_config(self.settings, instruction, tools, voice)
        )

    def voices(self) -> list[LiveVoiceSummary]:
        return [
            LiveVoiceSummary(id=name, style=style, jarvis=name == JARVIS_VOICE)
            for name, style in LIVE_VOICES.items()
        ]

    async def web_token(self, user: User, chat_id: uuid.UUID | None) -> VoiceTokenResponse:
        """For the web app: no access to anyone's computer, so no stage tools. The same
        context the text agent gets (persona rules, who is talking, the facts it knows,
        the procedures, the project), plus how to speak and the conversation so far."""
        context, question, project_instructions = "", "", ""
        if chat_id:
            chat = await self.chats.get_owned(chat_id, user.id)
            if not chat:
                raise NotFoundException("conversa não encontrada")
            messages = await self.chats.messages(chat.id)
            context = conversation_so_far(chat.summary, messages[chat.summarized :])
            question = messages[-1].content if messages else ""
            if chat.project_id:
                project = await ProjectRepository(self.db).get_owned(chat.project_id, user.id)
                project_instructions = project.instructions if project else ""
        persona = await PersonaRepository(self.db).active()
        voice = await self.voice_of(user)
        facts = await relevant_facts(self.db, self.settings, user.id, question)
        skills = await SkillRepository(self.db).index(self.settings, user.id)
        await self.db.commit()
        shared, _ = build_chat_context(
            user_name=user.full_name,
            summary="",
            recent=[],
            budget_chars=0,
            project_instructions=project_instructions,
            persona=voice_persona(self.settings),
            rules=persona.rules if persona else "",
            facts=[f.content for f in facts],
            skills=skills,
        )
        instruction = prompts.web_instruction(shared, context)
        declarations = [END_CONVERSATION, *gemini_live_declarations()]
        tools = [{"function_declarations": declarations}, {"google_search": {}}]
        config = live_config(self.settings, instruction, tools, voice)
        token = await make_token(self.settings, config)
        token.slow = slow_tools()
        return token

    async def transcribe(self, audio: bytes) -> TranscriptionResponse:
        """The classic voice: what was said, by Whisper on this server."""
        heard = await local.transcribe(self.settings, audio)
        return TranscriptionResponse(text=heard.text, seconds=heard.seconds)

    async def speak(self, body: SpeakRequest) -> bytes:
        """The classic voice: one sentence said by Piper, as a WAV."""
        return await local.speak(self.settings, body.text)

    async def run_tool(self, user: User, body: RunVoiceToolRequest) -> VoiceToolResponse:
        """A tool the voice model asked for in the web app: run and recorded here, like text."""
        if body.chat_id and not await self.chats.get_owned(body.chat_id, user.id):
            raise NotFoundException("conversa não encontrada")
        ctx = ToolContext(self.settings, user.id, body.chat_id, Channel.VOICE)
        return VoiceToolResponse(result=await loop.run_voice_tool(ctx, body.name, body.args))


def get_voice_service(db: DbSession, settings: SettingsDep) -> VoiceService:
    return VoiceService(db, settings)
