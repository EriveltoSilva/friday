"""Conversations with the assistant: typed, or a voice conversation's transcription.

Context is managed here, not by the browser: each question goes to the agent with
the persona, who is asking, the project's instructions, a summary of the old part
of the conversation and as many recent messages as fit `chat_context_chars`
(agents/context.py). When a conversation grows past `chat_fold_after` unsummarised
messages, the oldest are folded into the summary after the answer, in the
background, keeping the last `chat_keep_recent` word for word.
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.agents import runtime
from src.agents.context import build_chat_context
from src.agents.providers import MODELS, missing_key, model_name
from src.agents.runtime import DEFAULT_TITLE
from src.chats.enums import MessageRole
from src.chats.models import Chat, Message
from src.chats.repositories import ChatRepository
from src.chats.schemas import (ChatModelResponse, ChatQuery, ChatResponse,
                               CreateChatRequest, MessageResponse,
                               PatchChatRequest, SaveVoiceTurnRequest,
                               SendMessageRequest, VoiceTurnResponse)
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, get_sessionmaker, utcnow
from src.core.exceptions import (ConflictException, NotConfiguredException,
                                 NotFoundException)
from src.identity.models import User
from src.projects.repositories import ProjectRepository

log = logging.getLogger(__name__)


class ChatService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.chats = ChatRepository(db)
        self.projects = ProjectRepository(db)

    async def _own(self, user: User, chat_id: uuid.UUID) -> Chat:
        chat = await self.chats.get_owned(chat_id, user.id)
        if not chat:
            raise NotFoundException("conversa não encontrada")
        return chat

    async def _check_project(self, user: User, project_id: uuid.UUID) -> None:
        if not await self.projects.get_owned(project_id, user.id):
            raise NotFoundException("projeto não encontrado")

    # ---------------------------------------------------------------- conversations

    async def list_chats(self, user: User, query: ChatQuery) -> list[ChatResponse]:
        chats = await self.chats.list_for_user(user.id, query.project_id)
        return [ChatResponse.model_validate(c) for c in chats]

    async def create_chat(self, user: User, body: CreateChatRequest) -> ChatResponse:
        if body.project_id:
            await self._check_project(user, body.project_id)
        title = (body.title or DEFAULT_TITLE).strip() or DEFAULT_TITLE
        chat = Chat(user_id=user.id, title=title, project_id=body.project_id)
        self.chats.add(chat)
        await self.db.commit()
        return ChatResponse.model_validate(chat)

    async def get_chat(self, user: User, chat_id: uuid.UUID) -> ChatResponse:
        return ChatResponse.model_validate(await self._own(user, chat_id))

    async def patch_chat(
        self, user: User, chat_id: uuid.UUID, body: PatchChatRequest
    ) -> ChatResponse:
        chat = await self._own(user, chat_id)
        if body.title is not None:
            chat.title = body.title.strip() or chat.title
        if body.pinned is not None:
            chat.pinned = body.pinned
        if "project_id" in body.model_fields_set:
            if body.project_id:
                await self._check_project(user, body.project_id)
            chat.project_id = body.project_id
        await self.db.commit()
        return ChatResponse.model_validate(chat)

    async def delete_chat(self, user: User, chat_id: uuid.UUID) -> None:
        await self.chats.delete(await self._own(user, chat_id))
        await self.db.commit()

    async def list_messages(self, user: User, chat_id: uuid.UUID) -> list[MessageResponse]:
        chat = await self._own(user, chat_id)
        return [MessageResponse.model_validate(m) for m in await self.chats.messages(chat.id)]

    def list_models(self) -> list[ChatModelResponse]:
        active = model_name(self.settings)
        models = [
            ChatModelResponse(id=i, name=n, description=d, available=i == active)
            for i, n, d in MODELS
        ]
        if not any(m.available for m in models):
            models.insert(
                0, ChatModelResponse(id=active, name=active, description="", available=True)
            )
        return sorted(models, key=lambda m: not m.available)

    # ---------------------------------------------------------------- voice turns

    async def save_voice_turn(
        self, user: User, chat_id: uuid.UUID, body: SaveVoiceTurnRequest
    ) -> VoiceTurnResponse:
        """A turn of a voice conversation, as the browser heard it: saved like typed messages."""
        chat = await self._own(user, chat_id)
        seq = await self.chats.count_messages(chat.id)
        said, answer = body.user.strip(), body.assistant.strip()
        saved = []
        if said:
            saved.append(
                Message(chat_id=chat.id, seq=seq, role=MessageRole.USER, content=said, voice=True)
            )
        saved.append(
            Message(
                chat_id=chat.id,
                seq=seq + len(saved),
                role=MessageRole.ASSISTANT,
                content=answer,
                voice=True,
                model=self.settings.voice_model,
            )
        )
        self.db.add_all(saved)
        if seq == 0 and chat.title == DEFAULT_TITLE:
            chat.title = await runtime.make_title(self.settings, said or answer, answer)
        chat.updated_at = utcnow()
        try:
            await self.db.commit()
        except IntegrityError as e:
            raise ConflictException("a conversa mudou entretanto; tenta outra vez") from e
        return VoiceTurnResponse(
            messages=[MessageResponse.model_validate(m) for m in saved], title=chat.title
        )

    # ---------------------------------------------------------------- asking

    async def ask(
        self, user: User, chat_id: uuid.UUID, body: SendMessageRequest
    ) -> AsyncIterator[dict]:
        """Save the question; return the answer's events, to stream as they come.

        {"type": "delta", "text": "..."}                 a piece of the answer
        {"type": "done", "message": {...}, "title": "..."}
        {"type": "error", "detail": "..."}
        """
        chat = await self._own(user, chat_id)
        if key := missing_key(self.settings):
            raise NotConfiguredException(f"falta a {key} no backend/.env")
        seq = await self.chats.count_messages(chat.id)
        question = body.content.strip()
        self.db.add(Message(chat_id=chat.id, seq=seq, role=MessageRole.USER, content=question))
        chat.updated_at = utcnow()
        try:
            await self.db.commit()
        except IntegrityError as e:  # another question took this place a moment ago
            raise ConflictException("ainda estou a responder à pergunta anterior") from e

        project = (
            await self.projects.get_owned(chat.project_id, user.id) if chat.project_id else None
        )
        messages = await self.chats.messages(chat.id)
        system, history = build_chat_context(
            user_name=user.full_name,
            summary=chat.summary,
            recent=messages[chat.summarized :],
            budget_chars=self.settings.chat_context_chars,
            project_instructions=project.instructions if project else "",
        )
        first = seq == 0 and chat.title == DEFAULT_TITLE
        return self._answer(chat.id, seq + 1, question if first else None, system, history)

    async def _answer(
        self,
        chat_id: uuid.UUID,
        seq: int,
        title_from: str | None,
        system: str,
        history: list[dict],
    ) -> AsyncIterator[dict]:
        text, info, start = "", {}, time.monotonic()
        try:
            async for piece in runtime.stream_answer(self.settings, system, history, info):
                if piece:
                    text += piece
                    yield {"type": "delta", "text": piece}
        except Exception as e:
            log.exception("resposta")
            yield {"type": "error", "detail": runtime.model_error(e)}
            if not text:
                return
        # saved with a session of its own: the request's may be closed while this streams
        async with get_sessionmaker()() as db:
            chat = await db.get(Chat, chat_id)
            if not chat:  # deleted while the answer was being written
                return
            msg = Message(
                chat_id=chat_id,
                seq=seq,
                role=MessageRole.ASSISTANT,
                content=text,
                sources=info.get("sources", []),
                model=model_name(self.settings),
                tokens=info.get("tokens"),
                ms=round((time.monotonic() - start) * 1000),
            )
            db.add(msg)
            if title_from is not None:
                chat.title = await runtime.make_title(self.settings, title_from, text)
            chat.updated_at = utcnow()
            await db.commit()
            message = MessageResponse.model_validate(msg).model_dump(mode="json")
            yield {"type": "done", "message": message, "title": chat.title}


async def fold_old_messages(chat_id: uuid.UUID, settings: Settings) -> None:
    """Long conversation: fold its oldest unsummarised messages into the summary."""
    try:
        async with get_sessionmaker()() as db:
            chats = ChatRepository(db)
            chat = await chats.get(chat_id)
            if not chat:
                return
            messages = await chats.messages(chat_id)
            if len(messages) - chat.summarized <= settings.chat_fold_after:
                return
            fold = messages[chat.summarized : len(messages) - settings.chat_keep_recent]
            summary = await runtime.summarize(settings, chat.summary, fold)
            if summary:
                chat.summary = summary
                chat.summarized += len(fold)
                await db.commit()
    except Exception:
        log.exception("resumo da conversa %s", chat_id)


def get_chat_service(db: DbSession, settings: SettingsDep) -> ChatService:
    return ChatService(db, settings)
