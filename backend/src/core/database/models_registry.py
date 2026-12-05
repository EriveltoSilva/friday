"""Every model, imported once so Base.metadata knows them all (Alembic, seeds).

A new model is not seen by `alembic revision --autogenerate` until it is imported here.
"""

from src.chats.models import Chat, Message
from src.identity.models import User
from src.projects.models import Project

__all__ = ["Chat", "Message", "Project", "User"]
