"""The agent's answers in a conversation: ask, retry the last answer, confirm a tool.

Each answer is an agent run (agents/runs.py: one at a time per conversation) driven
by the loop (agents/loop.py). The events stream to the browser as they come; the
answer is saved when the run ends, stopped or not. A run that stops to ask for a
confirmation saves nothing yet: it waits in the database until the user answers.
"""

import datetime as dt
import logging
import time
import uuid
from collections.abc import AsyncIterator
from zoneinfo import ZoneInfo

import anyio
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents import errors, intro, learning, limits, loop, routing, runs, runtime
from src.agents.context import build_chat_context
from src.agents.enums import RunStatus
from src.agents.memory import extract_memories, learn_from_turns, relevant_facts
from src.agents.models import AgentRun
from src.agents.prompts import DELEGATE, PERSONA, brief_note, morning_note
from src.agents.providers import missing_key, resolve_model
from src.agents.repositories import PersonaRepository, RunRepository
from src.agents.runtime import DEFAULT_TITLE
from src.agents.tools import ToolContext, available
from src.brief.repositories import BriefRepository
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
from src.identity.repositories import SettingsRepository
from src.identity.schemas import SettingsResponse
from src.jobs.repositories import morning
from src.projects.repositories import ProjectRepository
from src.skills.repositories import SkillRepository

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
        self.user_name = "o utilizador"
        self.intro_answers = 0  # the welcome chat: the user's answers so far (agents/intro.py)
        self.intro_over = False
        self.area = ""  # the workspace: a project's chats share their project's folder

    async def _own(self, user: User, chat_id: uuid.UUID) -> Chat:
        chat = await self.chats.get_owned(chat_id, user.id)
        if not chat:
            raise NotFoundException("conversa não encontrada")
        return chat

    async def _model(self, chat: Chat, question: str = "") -> str:
        """The chat's model (or, with none of its own, the one the question calls for:
        agents/routing.py), or the next free one while it is out (agents/limits.py)."""
        routed = None
        if not chat.model and question:
            last = await self.chats.last_message(chat.id)
            used = len(last.tool_calls or []) if last and last.role == MessageRole.ASSISTANT else 0
            routed = routing.route(self.settings, question, used)
        model = routed or resolve_model(self.settings, chat.model)
        if key := missing_key(self.settings, model):
            raise NotConfiguredException(f"falta a {key} no backend/.env")
        return await limits.pick(self.settings, model)

    async def _context(
        self, chat: Chat, user: User, messages: list[Message], question: str
    ) -> tuple[str, list[dict]]:
        self.user_name = user.full_name
        self.area = f"projects/{chat.project_id}" if chat.project_id else ""
        persona = await PersonaRepository(self.db).active()
        project = (
            await ProjectRepository(self.db).get_owned(chat.project_id, user.id)
            if chat.project_id
            else None
        )
        facts = await relevant_facts(self.db, self.settings, user.id, question)
        await self.db.commit()  # last_used_at of the facts
        prefs = SettingsResponse.model_validate(await SettingsRepository(self.db).data(user.id))
        system, history = build_chat_context(
            user_name=user.full_name,
            summary=chat.summary,
            recent=messages[chat.summarized :],
            budget_chars=self.settings.chat_context_chars,
            project_instructions=project.instructions if project else "",
            persona=persona.content if persona else PERSONA,
            rules=persona.rules if persona else "",
            facts=[f.content for f in facts],
            skills=await SkillRepository(self.db).index(self.settings, user.id),
            guidance=DELEGATE[prefs.delegate],  # the user's choice: part of the fixed start
        )
        if prefs.brief.on_first_chat and chat.kind == "chat":
            system += await self._morning(user)
        if chat.kind == "intro":
            answers = [m for m in messages if m.role == MessageRole.USER]
            self.intro_answers = len(answers)
            skipped = answers and intro.wants_skip(answers[-1].content)
            n = intro.QUESTIONS if skipped else min(self.intro_answers, intro.QUESTIONS)
            system += intro.note(n, user.full_name)
            self.intro_over = n >= intro.QUESTIONS
        return system, history

    async def _morning(self, user: User) -> str:
        """The brief, on the day's first question only (and only with something to say)."""
        tz = ZoneInfo(self.settings.timezone)
        start = dt.datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        if await self.chats.questions_since(user.id, start) != 1:
            return ""
        brief = await BriefRepository(self.db).of_day(user.id, start.date())
        if brief and brief.status == "ready" and brief.text:
            return brief_note(brief.text)
        unread, today = await morning(self.db, user.id, start, start + dt.timedelta(days=1))
        return morning_note(unread, today) if unread or today else ""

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
        question = body.content.strip()
        model = await self._model(chat, question)
        await self._close_waiting(chat)
        await learning.on_next_message(chat.id, question)  # was the last answer wrong?
        run = await runs.start(self.settings, chat.id, user.id, model, body.if_busy)
        seq = await self.chats.count_messages(chat.id)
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
        model = await self._model(chat)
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
        ctx = ToolContext(
            self.settings,
            user_id,
            chat_id,
            run_id=run.id,
            no_tools=self.intro_answers > 0,
            area=self.area,
            hidden=await available.hidden(user_id),
        )
        start = time.monotonic()
        ended = False
        try:
            try:
                if approve is not None:
                    async for event in loop.resolve_pending(ctx, run.id, state, approve):
                        yield event
                    state["status"] = "waiting" if state["pending"] else "running"
                if not state["pending"]:
                    async for event in self._run_with_fallback(ctx, run, system, history, state):
                        yield event
            except Exception as e:
                log.exception("resposta")
                state["status"] = "failed"
                yield errors.event(errors.explain(e))
            if state["status"] == "waiting":
                await runs.pause(run.id, state)
                ended = True
                return
            if state["status"] == "cancelled":
                yield errors.event(errors.CANCELLED)
            saved = await self._save(run, chat_id, user_id, seq, title_from, state, start)
            await runs.finish(run.id, RUN_STATUS.get(state["status"], RunStatus.DONE), state)
            ended = True
            question = next((h["text"] for h in reversed(history) if h["role"] == "user"), "")
            message_id = self._saved[2] if self._saved else None
            await learning.after_run(run.id, user_id, question, state, message_id)
            if saved:
                yield {"type": "done", "message": saved[0], "title": saved[1]}
        finally:
            if not ended:  # the browser went away mid-answer: keep what was written
                with anyio.CancelScope(shield=True):
                    await self._save(run, chat_id, user_id, seq, title_from, state, start)
                    await runs.finish(run.id, RunStatus.CANCELLED, state)

    async def _run_with_fallback(
        self, ctx: ToolContext, run: AgentRun, system: str, history: list[dict], state: dict
    ) -> AsyncIterator[dict]:
        """The loop on the run's model; when a provider fails (quota, credit, down...), it is
        noted and the run goes on with the next free model, told what happened and the
        user's exact words (agents/limits.py). Never after a cancel or a stall."""
        tried = [run.model]
        note = ""
        while True:
            try:
                async for event in loop.run_agent(
                    ctx, run.id, run.model, system + note, history, state
                ):
                    yield event
                return
            except Exception as e:
                failure = limits.limit_from(e)
                local = run.model.startswith("pc:")  # the PC's model: never a cloud one
                if not failure or local or len(tried) > self.settings.agent_fallbacks:
                    raise
                kind, until = failure
                await limits.mark(limits.key_of(self.settings, run.model, kind), kind, until)
                nxt = await limits.next_model(self.settings, tried)
                if not nxt:
                    raise
                log.warning("modelo %s indisponível (%s): passa para %s", run.model, kind, nxt)
                words = next((h["text"] for h in reversed(history) if h["role"] == "user"), "")
                note = limits.handoff_note(self.user_name, run.model, kind, until, words)
                yield {
                    "type": "switch",
                    "model": nxt,
                    "detail": f"{limits.model_label(run.model)} {limits.BECAUSE[kind]}: "
                    f"continua o {limits.model_label(nxt)}.",
                }
                if state["text"] and not state["text"].endswith("\n\n"):
                    state["text"] += "\n\n"
                run.model = nxt
                tried.append(nxt)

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
            await db.flush()
            await RunRepository(db).link_answer(run.id, msg.id)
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
        if not self.intro_answers:  # the welcome chat learns once, at its end
            await extract_memories(self.settings, user_id, message_id)
        await learning.learn_ready(self.settings, chat_id)
        if self.intro_over:  # the welcome chat ended: one memory pass over all of it
            async with get_sessionmaker()() as db:
                messages = await ChatRepository(db).messages(chat_id)
            await learn_from_turns(self.settings, user_id, chat_id, messages)


def get_answer_service(db: DbSession, settings: SettingsDep) -> AnswerService:
    return AnswerService(db, settings)
