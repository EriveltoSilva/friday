import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.chats.models import Chat, Message


class ChatRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, chat_id: uuid.UUID) -> Chat | None:
        return await self.db.get(Chat, chat_id)

    async def get_owned(self, chat_id: uuid.UUID, user_id: uuid.UUID) -> Chat | None:
        chat = await self.db.get(Chat, chat_id)
        return chat if chat and chat.user_id == user_id else None

    async def list_for_user(
        self, user_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> list[Chat]:
        query = select(Chat).where(Chat.user_id == user_id)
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
