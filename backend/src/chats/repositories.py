import datetime as dt
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.chats.enums import MessageRole
from src.chats.models import Chat, Message
from src.core.database import any_word_query


class ChatRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, chat_id: uuid.UUID, for_update: bool = False) -> Chat | None:
        return await self.db.get(Chat, chat_id, with_for_update=for_update)

    async def get_owned(self, chat_id: uuid.UUID, user_id: uuid.UUID) -> Chat | None:
        chat = await self.db.get(Chat, chat_id)
        return chat if chat and chat.user_id == user_id else None

    async def list_for_user(
        self, user_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> list[Chat]:
        query = select(Chat).where(Chat.user_id == user_id, Chat.kind != "agent")
        if project_id:
            query = query.where(Chat.project_id == project_id)
        return list((await self.db.scalars(query.order_by(Chat.updated_at.desc()))).all())

    def add(self, chat: Chat) -> None:
        self.db.add(chat)

    async def delete(self, chat: Chat) -> None:
        await self.db.delete(chat)

    async def messages(self, chat_id: uuid.UUID) -> list[Message]:
        query = select(Message).where(Message.chat_id == chat_id).order_by(Message.seq)
        return list((await self.db.scalars(query)).all())

    async def count_messages(self, chat_id: uuid.UUID) -> int:
        query = select(func.count()).select_from(Message).where(Message.chat_id == chat_id)
        return await self.db.scalar(query) or 0

    async def questions_since(self, user_id: uuid.UUID, since: dt.datetime) -> int:
        query = (
            select(func.count())
            .select_from(Message)
            .join(Chat, Chat.id == Message.chat_id)
            .where(
                Chat.user_id == user_id,
                Message.role == MessageRole.USER,
                Message.created_at >= since,
            )
        )
        return await self.db.scalar(query) or 0

    async def search_messages(
        self, user_id: uuid.UUID, text: str, limit: int = 8
    ) -> list[tuple[Message, Chat]]:
        """The user's messages, in every conversation, that share words with `text`."""
        words = any_word_query(text)
        if not words:
            return []
        tsquery = func.to_tsquery("portuguese", words)
        tsv = func.to_tsvector("portuguese", Message.content)
        query = (
            select(Message, Chat)
            .join(Chat, Message.chat_id == Chat.id)
            .where(Chat.user_id == user_id, tsv.op("@@")(tsquery))
            .order_by(func.ts_rank(tsv, tsquery).desc(), Message.created_at.desc())
            .limit(limit)
        )
        return [(m, c) for m, c in (await self.db.execute(query)).all()]

    async def delete_message(self, message: Message) -> None:
        await self.db.delete(message)
