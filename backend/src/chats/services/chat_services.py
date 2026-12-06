"""Conversations: list, create, change, delete, their messages and models, voice turns,
and stopping the agent."""

import hashlib
import logging
import uuid
from pathlib import Path

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import engines, intro, runs, runtime, workspace
from src.agents.enums import RunStatus
from src.agents.memory import learn_from_turns
from src.agents.providers import has_key, known, local, model_name, offered, provider_of
from src.agents.repositories import RunRepository
from src.agents.runtime import DEFAULT_TITLE
from src.chats.enums import MessageRole
from src.chats.models import Chat, Message
from src.chats.repositories import ChatRepository
from src.chats.schemas import (
    ChatModelResponse,
    ChatQuery,
    ChatResponse,
    CreateChatRequest,
    EnginesResponse,
    MessageResponse,
    PatchChatRequest,
    PendingConfirmation,
    RateMessageRequest,
    SaveVoiceTurnRequest,
    VoiceTurnResponse,
    WorkspaceFileSummary,
)
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, get_sessionmaker, utcnow
from src.core.exceptions import BadRequestException, ConflictException, NotFoundException
from src.identity.models import User
from src.identity.repositories import SettingsRepository
from src.projects.repositories import ProjectRepository

log = logging.getLogger(__name__)


class ChatService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.chats = ChatRepository(db)
        self.projects = ProjectRepository(db)

    async def own(self, user: User, chat_id: uuid.UUID) -> Chat:
        chat = await self.chats.get_owned(chat_id, user.id)
        if not chat:
            raise NotFoundException("conversa não encontrada")
        return chat

    async def _check_project(self, user: User, project_id: uuid.UUID) -> None:
        if not await self.projects.get_owned(project_id, user.id):
            raise NotFoundException("projeto não encontrado")

    def _check_model(self, model: str) -> None:
        if not known(self.settings, model):
            raise BadRequestException(f"modelo desconhecido: {model}")
        if not has_key(self.settings, provider_of(self.settings, model)):
            raise BadRequestException(f"o modelo {model} não está disponível neste servidor")

    def _folder(self, user: User, chat: Chat) -> Path:
        area = f"projects/{chat.project_id}" if chat.project_id else f"chats/{chat.id}"
        return workspace.area_dir(self.settings, user.id, area)

    async def files(self, user: User, chat_id: uuid.UUID) -> list[WorkspaceFileSummary]:
        folder = self._folder(user, await self.own(user, chat_id))
        return [WorkspaceFileSummary(**f) for f in workspace.list_files(folder)]

    async def file(self, user: User, chat_id: uuid.UUID, path: str) -> Path:
        folder = self._folder(user, await self.own(user, chat_id))
        try:
            return workspace.file_path(folder, path)
        except workspace.WorkspaceError as e:
            raise NotFoundException(str(e)) from e

    # ---------------------------------------------------------------- conversations

    async def list_chats(self, user: User, query: ChatQuery) -> list[ChatResponse]:
        chats = await self.chats.list_for_user(user.id, query.project_id)
        return [ChatResponse.model_validate(c) for c in chats]

    async def create_chat(self, user: User, body: CreateChatRequest) -> ChatResponse:
        if body.project_id:
            await self._check_project(user, body.project_id)
        if body.model:
            self._check_model(body.model)
        title = (body.title or DEFAULT_TITLE).strip() or DEFAULT_TITLE
        chat = Chat(user_id=user.id, title=title, project_id=body.project_id, model=body.model)
        self.chats.add(chat)
        await self.db.commit()
        return ChatResponse.model_validate(chat)

    async def get_chat(self, user: User, chat_id: uuid.UUID) -> ChatResponse:
        chat = ChatResponse.model_validate(await self.own(user, chat_id))
        for run in await RunRepository(self.db).unfinished(chat_id):
            pending = (run.state or {}).get("pending")
            if run.status == RunStatus.WAITING and pending:
                chat.pending = PendingConfirmation(
                    tool_call_id=pending["tool_call_id"],
                    name=pending["call"]["name"],
                    label=pending["label"],
                    text=run.state.get("text", ""),
                )
        return chat

    async def patch_chat(
        self, user: User, chat_id: uuid.UUID, body: PatchChatRequest
    ) -> ChatResponse:
        chat = await self.own(user, chat_id)
        if body.title is not None:
            chat.title = body.title.strip() or chat.title
        if body.pinned is not None:
            chat.pinned = body.pinned
        if "project_id" in body.model_fields_set:
            if body.project_id:
                await self._check_project(user, body.project_id)
            chat.project_id = body.project_id
        if "model" in body.model_fields_set:
            if body.model:
                self._check_model(body.model)
            chat.model = body.model
        await self.db.commit()
        return ChatResponse.model_validate(chat)

    async def delete_chat(self, user: User, chat_id: uuid.UUID) -> None:
        await self.chats.delete(await self.own(user, chat_id))
        await self.db.commit()

    async def list_messages(self, user: User, chat_id: uuid.UUID) -> list[MessageResponse]:
        chat = await self.own(user, chat_id)
        return [MessageResponse.model_validate(m) for m in await self.chats.messages(chat.id)]

    async def rate(
        self, user: User, chat_id: uuid.UUID, message_id: uuid.UUID, body: RateMessageRequest
    ) -> MessageResponse:
        """👍/👎 on an answer: kept on the message and on the run that wrote it (O9)."""
        chat = await self.own(user, chat_id)
        msg = await self.chats.message(chat.id, message_id)
        if not msg or msg.role != MessageRole.ASSISTANT:
            raise NotFoundException("resposta não encontrada")
        msg.rating = body.rating or None
        await RunRepository(self.db).rate_answer(msg.id, msg.rating)
        await self.db.commit()
        await self.db.refresh(msg)
        return MessageResponse.model_validate(msg)

    async def list_engines(self, user: User) -> EnginesResponse:
        found = await engines.where_installed(self.settings, user.id)
        return EnginesResponse(names=engines.NAMES, **found)

    async def list_models(self) -> list[ChatModelResponse]:
        """The models offered here (the bank's server's read again, at most every 5 min).
        The PC's (pc:<name>) are not listed: the desktop app offers them itself."""
        await local.refresh(self.settings)
        default = model_name(self.settings)
        models = [
            ChatModelResponse(
                id=i,
                name=n,
                description=d,
                available=has_key(self.settings, p),
                default=i == default,
            )
            for i, n, d, p in offered(self.settings)
        ]
        if not any(m.default for m in models):
            models.insert(
                0,
                ChatModelResponse(
                    id=default, name=default, description="", available=True, default=True
                ),
            )
        return sorted(models, key=lambda m: (not m.default, not m.available))

    async def cancel(self, user: User, chat_id: uuid.UUID) -> None:
        """Stop the agent in this conversation (what it wrote so far is kept)."""
        await self.own(user, chat_id)
        await runs.request_cancel(chat_id)

    # ---------------------------------------------------------------- voice turns

    async def start_intro(self, user: User) -> ChatResponse:
        """The welcome chat: its opener is already there; the user answers it."""
        chat = Chat(user_id=user.id, title=intro.TITLE, kind="intro")
        self.db.add(chat)
        await self.db.flush()
        first = user.full_name.split()[0] if user.full_name else user.username
        self.db.add(
            Message(chat_id=chat.id, seq=0, role=MessageRole.ASSISTANT, content=intro.opener(first))
        )
        repo = SettingsRepository(self.db)
        await repo.save(user.id, {**await repo.data(user.id), "intro_done": True})
        await self.db.commit()
        return ChatResponse.model_validate(chat)

    async def end_voice_call(self, user: User, chat_id: uuid.UUID) -> uuid.UUID:
        """Checks the chat is theirs; the memory pass (learn_from_call) runs after the
        response, for the user returned."""
        chat = await self.own(user, chat_id)
        return chat.user_id

    async def save_voice_turn(
        self, user: User, chat_id: uuid.UUID, body: SaveVoiceTurnRequest
    ) -> VoiceTurnResponse:
        """A turn of a voice conversation, as the browser heard it: saved like typed messages."""
        chat = await self.own(user, chat_id)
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


async def learn_from_call(
    settings: Settings, user_id: uuid.UUID, chat_id: uuid.UUID, started_at
) -> None:
    """A voice call ended: one memory pass over its turns (agents/memory.py)."""
    async with get_sessionmaker()() as db:
        messages = await ChatRepository(db).messages(chat_id)
    turns = [m for m in messages if m.voice and (not started_at or m.created_at >= started_at)]
    if not started_at:  # no start given: the voice turns at the end of the chat
        turns = []
        for m in reversed(messages):
            if not m.voice:
                break
            turns.insert(0, m)
    await learn_from_turns(settings, user_id, chat_id, turns)


def fingerprint(summary: str, messages: list[Message]) -> str:
    """What a fold was made from: if any of it changed meanwhile (a retry, a deleted
    answer, another fold), the new summary is dropped instead of saved."""
    h = hashlib.sha256(summary.encode())
    for m in messages:
        h.update(f"\x00{m.id}\x00{m.content}".encode())
    return h.hexdigest()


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
            start, end = chat.summarized, len(messages) - settings.chat_keep_recent
            fold = messages[start:end]
            before = fingerprint(chat.summary, fold)
            summary = await runtime.summarize(settings, chat.summary, fold)
            if not summary:
                return
        async with get_sessionmaker()() as db:  # fresh: what is there now, locked
            chats = ChatRepository(db)
            chat = await chats.get(chat_id, for_update=True)
            if not chat or chat.summarized != start:
                return
            now = (await chats.messages(chat_id))[start:end]
            if fingerprint(chat.summary, now) != before:
                log.info("resumo da conversa %s descartado: mudou entretanto", chat_id)
                return
            chat.summary = summary
            chat.summarized = end
            await db.commit()
    except Exception:
        log.exception("resumo da conversa %s", chat_id)


def get_chat_service(db: DbSession, settings: SettingsDep) -> ChatService:
    return ChatService(db, settings)
