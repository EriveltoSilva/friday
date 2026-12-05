"""Data the app needs to exist at start-up."""

import logging

from src.core.config import Settings
from src.core.database import get_sessionmaker
from src.core.security import hash_password
from src.identity.enums import UserRole
from src.identity.models import User
from src.identity.repositories import UserRepository

log = logging.getLogger(__name__)


async def ensure_admin(settings: Settings) -> None:
    """Create the admin from BAIO_ADMIN_* if it doesn't exist yet."""
    if not (settings.admin_username and settings.admin_email and settings.admin_password):
        return
    async with get_sessionmaker()() as db:
        users = UserRepository(db)
        username = settings.admin_username.lower()
        if await users.get_by_username(username):
            return
        users.add(
            User(
                username=username,
                email=settings.admin_email.lower(),
                full_name=settings.admin_full_name,
                password_hash=hash_password(settings.admin_password.get_secret_value()),
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
        log.warning("conta de administrador criada: %s", username)
