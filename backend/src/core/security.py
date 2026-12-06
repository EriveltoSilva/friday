"""Passwords, login tokens and who is making the request.

    hash_password / verify_password     argon2
    create_access_token(user, settings) a JWT (HS256, JWT_SECRET) the clients send back
                                        as `Authorization: Bearer ...`
    CurrentUser                         the logged-in user, for protected routes (401 otherwise)
    AdminUser / require_role(...)       ...who must also have a role (403 otherwise)

The token's claims (sub, username, full_name, role) are what the frontend shows
without asking again. SSO (Entra ID) will replace the password form later; the
token and everything after it stay the same (accounts are matched by email).
"""

import base64
import datetime as dt
import hashlib
import hmac
import logging
import secrets
import uuid
from functools import lru_cache
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.config import Settings, SettingsDep
from src.core.database import DbSession
from src.core.exceptions import UnauthenticatedException, UnauthorizedException
from src.identity.enums import UserRole
from src.identity.models import User
from src.identity.repositories import UserRepository

log = logging.getLogger(__name__)
_hasher = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


@lru_cache
def _random_secret() -> str:
    log.warning("falta JWT_SECRET no .env; as sessões não sobrevivem a um reinício")
    return secrets.token_urlsafe(48)


def _jwt_secret(settings: Settings) -> str:
    return settings.jwt_secret.get_secret_value() if settings.jwt_secret else _random_secret()


def sign(settings: Settings, text: str) -> str:
    """An HMAC of `text` with a key derived from the server's secret (organisation skills)."""
    key = hashlib.sha256(f"skills:{_jwt_secret(settings)}".encode()).digest()
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


def signed(settings: Settings, text: str, signature: str | None) -> bool:
    return bool(signature) and hmac.compare_digest(sign(settings, text), signature or "")


def _vault(settings: Settings):
    from cryptography.fernet import Fernet

    key = hashlib.sha256(f"vault:{_jwt_secret(settings)}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def seal(settings: Settings, text: str) -> str:
    """Encrypt a secret kept for the user (an MCP connection's key), with the server's secret."""
    return _vault(settings).encrypt(text.encode()).decode()


def unseal(settings: Settings, token: str) -> str | None:
    """The secret back; None when it can't be read (the server's secret changed)."""
    from cryptography.fernet import InvalidToken

    try:
        return _vault(settings).decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def create_access_token(user: User, settings: Settings) -> str:
    claims = {
        "sub": str(user.id),
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "exp": dt.datetime.now(dt.UTC) + dt.timedelta(days=settings.jwt_days),
    }
    return jwt.encode(claims, _jwt_secret(settings), algorithm=ALGORITHM)


async def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: SettingsDep,
    db: DbSession,
) -> User:
    """The user the request's token belongs to; a deactivated account's tokens stop at once."""
    if not creds:
        raise UnauthenticatedException("sessão necessária")
    try:
        claims = jwt.decode(creds.credentials, _jwt_secret(settings), algorithms=[ALGORITHM])
        user = await UserRepository(db).get(uuid.UUID(claims["sub"]))
    except (jwt.InvalidTokenError, KeyError, ValueError) as e:
        raise UnauthenticatedException("sessão inválida ou expirada") from e
    if not user or not user.is_active:
        raise UnauthenticatedException("conta inexistente ou desativada")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: str):
    """A dependency: the logged-in user, if they have one of these roles (403 otherwise)."""

    async def guard(user: CurrentUser) -> User:
        if user.role not in roles:
            raise UnauthorizedException("não tens permissão para isto")
        return user

    return guard


AdminUser = Annotated[User, Depends(require_role(UserRole.ADMIN))]
