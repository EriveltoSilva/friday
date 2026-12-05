"""The agent's answers in a conversation: ask, retry the last answer, confirm a tool.

Each answer is an agent run (agents/runs.py: one at a time per conversation) driven
by the loop (agents/loop.py). The events stream to the browser as they come; the
answer is saved when the run ends, stopped or not. A run that stops to ask for a
confirmation saves nothing yet: it waits in the database until the user answers.
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator

import anyio
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import loop, runs, runtime
from src.agents.context import build_chat_context
from src.agents.enums import RunStatus
from src.agents.memory import extract_memories, relevant_facts
from src.agents.models import AgentRun
from src.agents.prompts import PERSONA
from src.agents.providers import missing_key, resolve_model
from src.agents.repositories import PersonaRepository, RunRepository
from src.agents.runtime import DEFAULT_TITLE
from src.agents.tools import ToolContext
from src.chats.enums import MessageRole
from src.chats.models import Chat, Message
from src.chats.repositories import ChatRepository
from src.chats.schemas import (
    ConfirmToolCallRequest,
    MessageResponse,
    RetryAnswerRequest,
    SendMessageRequest,
)
from src.chats.services.chat_services import fold_old_messages
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, get_sessionmaker, utcnow
from src.core.exceptions import (
    BadRequestException,
    ConflictException,
    NotConfiguredException,
    NotFoundException,
)
from src.identity.models import User
from src.projects.repositories import ProjectRepository

log = logging.getLogger(__name__)
RUN_STATUS = {
    "done": RunStatus.DONE,
    "limit": RunStatus.DONE,
    "cancelled": RunStatus.CANCELLED,
    "failed": RunStatus.FAILED,
}


class AnswerService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.chats = ChatRepository(db)
        self._saved: tuple[uuid.UUID, uuid.UUID, uuid.UUID] | None = None  # chat, user, message

    async def _own(self, user: User, chat_id: uuid.UUID) -> Chat:
        chat = await self.chats.get_owned(chat_id, user.id)
        if not chat:
            raise NotFoundException("conversa não encontrada")
        return chat

    def _model(self, chat: Chat) -> str:
        model = resolve_model(self.settings, chat.model)
        if key := missing_key(self.settings, model):
            raise NotConfiguredException(f"falta a {key} no backend/.env")
        return model

    async def _context(
        self, chat: Chat, user: User, messages: list[Message], question: str
    ) -> tuple[str, list[dict]]:
        persona = await PersonaRepository(self.db).active()
        project = (
            await ProjectRepository(self.db).get_owned(chat.project_id, user.id)
            if chat.project_id
            else None
        )
        facts = await relevant_facts(self.db, self.settings, user.id, question)
        await self.db.commit()  # last_used_at of the facts
        return build_chat_context(
            user_name=user.full_name,
            summary=chat.summary,
            recent=messages[chat.summarized :],
            budget_chars=self.settings.chat_context_chars,
            project_instructions=project.instructions if project else "",
            persona=persona.content if persona else PERSONA,
            rules=persona.rules if persona else "",
            facts=[f.content for f in facts],
        )

    async def _close_waiting(self, chat: Chat) -> None:
        """A new question while a tool waits for a yes: that answer ends here, saying the
        action was not done (else the old question stays unanswered and the model, seeing
        it again, asks for the same thing)."""
        for run in await RunRepository(self.db).unfinished(chat.id):
            pending = (run.state or {}).get("pending")
            if run.status != RunStatus.WAITING or not pending:
                continue
            state = run.state
            note = f"_Não fiz: {pending['label']} (ficou sem confirmação)._"
            tools = [
                *state.get("tools", []),
                {"name": pending["call"]["name"], "status": "refused",
                 "label": f"Sem confirmação: {pending['label']}"},
            ]  # fmt: skip
            self.db.add(
                Message(
                    chat_id=chat.id,
                    seq=await self.chats.count_messages(chat.id),
                    role=MessageRole.ASSISTANT,
                    content=f"{state['text'].rstrip()}\n\n{note}".strip(),
                    sources=state.get("sources", []),
                    model=run.model,
                    tool_calls=tools,
                )
            )
            await self.db.commit()

    # ---------------------------------------------------------------- the three ways in

    async def ask(
        self, user: User, chat_id: uuid.UUID, body: SendMessageRequest
    ) -> AsyncIterator[dict]:
        """Save the question; return the answer's events, to stream as they come."""
        chat = await self._own(user, chat_id)
        model = self._model(chat)
        await self._close_waiting(chat)
        run = await runs.start(self.settings, chat.id, user.id, model, body.if_busy)
        seq = await self.chats.count_messages(chat.id)
        question = body.content.strip()
        self.db.add(Message(chat_id=chat.id, seq=seq, role=MessageRole.USER, content=question))
        chat.updated_at = utcnow()
        try:
            await self.db.commit()
        except IntegrityError as e:  # another question took this place a moment ago
            await runs.finish(run.id, RunStatus.FAILED, {}, "a conversa mudou")
            raise ConflictException("ainda estou a responder à pergunta anterior") from e
        messages = await self.chats.messages(chat.id)
        system, history = await self._context(chat, user, messages, question)
        first = seq == 0 and chat.title == DEFAULT_TITLE
        return self._stream(
            run, chat.id, user.id, seq + 1, question if first else None, system, history,
            loop.new_state(),
        )  # fmt: skip

    async def retry(
        self, user: User, chat_id: uuid.UUID, body: RetryAnswerRequest
    ) -> AsyncIterator[dict]:
        """Answer the last question again (the last answer, if any, is replaced)."""
        chat = await self._own(user, chat_id)
        model = self._model(chat)
        run = await runs.start(self.settings, chat.id, user.id, model, body.if_busy)
        messages = await self.chats.messages(chat.id)
        if messages and messages[-1].role == MessageRole.ASSISTANT:
            await self.chats.delete_message(messages.pop())
        if not messages or messages[-1].role != MessageRole.USER:
            await self.db.rollback()
            await runs.finish(run.id, RunStatus.FAILED, {}, "nada para repetir")
            raise BadRequestException("não há nenhuma pergunta para responder outra vez")
        chat.summarized = min(chat.summarized, len(messages) - 1)
        await self.db.commit()
        system, history = await self._context(chat, user, messages, messages[-1].content)
        return self._stream(
            run, chat.id, user.id, len(messages), None, system, history, loop.new_state()
        )

    async def confirm(
        self, user: User, chat_id: uuid.UUID, call_id: uuid.UUID, body: ConfirmToolCallRequest
    ) -> AsyncIterator[dict]:
        """The user's yes or no to an irreversible tool: the run carries on from there."""
        chat = await self._own(user, chat_id)
        waiting: AgentRun | None = next(
            (
                r
                for r in await RunRepository(self.db).unfinished(chat.id)
                if r.status == RunStatus.WAITING
                and (r.state.get("pending") or {}).get("tool_call_id") == str(call_id)
            ),
            None,
        )
        if waiting is None:
            raise NotFoundException("não há nenhuma ação à espera dessa confirmação")
        await runs.resume(waiting)
        messages = await self.chats.messages(chat.id)
        question = messages[-1].content if messages else ""
        system, history = await self._context(chat, user, messages, question)
        first = len(messages) == 1 and chat.title == DEFAULT_TITLE
        return self._stream(
            waiting, chat.id, user.id, len(messages), question if first else None, system,
            history, dict(waiting.state), approve=body.approve,
        )  # fmt: skip

    # ---------------------------------------------------------------- the run itself

    async def _stream(
        self,
        run: AgentRun,
        chat_id: uuid.UUID,
        user_id: uuid.UUID,
        seq: int,
        title_from: str | None,
        system: str,
        history: list[dict],
        state: dict,
        approve: bool | None = None,
    ) -> AsyncIterator[dict]:
        ctx = ToolContext(self.settings, user_id, chat_id)
        start = time.monotonic()
        ended = False
        try:
            try:
                if approve is not None:
                    async for event in loop.resolve_pending(ctx, run.id, state, approve):
                        yield event
                    state["status"] = "waiting" if state["pending"] else "running"
                if not state["pending"]:
                    async for event in loop.run_agent(
                        ctx, run.id, run.model, system, history, state
                    ):
                        yield event
            except Exception as e:
                log.exception("resposta")
                state["status"] = "failed"
                yield {"type": "error", "detail": runtime.model_error(e)}
            if state["status"] == "waiting":
                await runs.pause(run.id, state)
                ended = True
                return
            if state["status"] == "cancelled":
                yield {"type": "error", "detail": "Interrompido."}
            saved = await self._save(run, chat_id, user_id, seq, title_from, state, start)
            await runs.finish(run.id, RUN_STATUS.get(state["status"], RunStatus.DONE), state)
            ended = True
            if saved:
                yield {"type": "done", "message": saved[0], "title": saved[1]}
        finally:
            if not ended:  # the browser went away mid-answer: keep what was written
                with anyio.CancelScope(shield=True):
                    await self._save(run, chat_id, user_id, seq, title_from, state, start)
                    await runs.finish(run.id, RunStatus.CANCELLED, state)

    async def _save(
        self,
        run: AgentRun,
        chat_id: uuid.UUID,
        user_id: uuid.UUID,
        seq: int,
        title_from: str | None,
        state: dict,
        start: float,
    ) -> tuple[dict, str] | None:
        """The answer, as a message (its own session: the request's may be closed by now)."""
        if not state["text"] and not state["tools"]:
            return None
        async with get_sessionmaker()() as db:
            chat = await db.get(Chat, chat_id)
            if not chat:  # deleted while the answer was being written
                return None
            msg = Message(
                chat_id=chat_id,
                seq=seq,
                role=MessageRole.ASSISTANT,
                content=state["text"],
                sources=state["sources"],
                model=run.model,
                tokens=state["tokens"] or None,
                ms=round((time.monotonic() - start) * 1000),
                tool_calls=state["tools"],
            )
            db.add(msg)
            if title_from is not None:
                chat.title = await runtime.make_title(self.settings, title_from, state["text"])
            chat.updated_at = utcnow()
            try:
                await db.commit()
            except IntegrityError:  # its place was taken (a retry raced it): drop it
                return None
            self._saved = (chat_id, user_id, msg.id)
            return MessageResponse.model_validate(msg).model_dump(mode="json"), chat.title

    async def after_answer(self) -> None:
        """In the background, once the answer is out: fold old messages, learn about the user."""
        if not self._saved:
            return
        chat_id, user_id, message_id = self._saved
        await fold_old_messages(chat_id, self.settings)
        await extract_memories(self.settings, user_id, message_id)


def get_answer_service(db: DbSession, settings: SettingsDep) -> AnswerService:
    return AnswerService(db, settings)
