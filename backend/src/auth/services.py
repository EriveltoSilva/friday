"""Accounts and login.

Who can sign up: `allow_signup`, and an email in `signup_domains` when that list
isn't empty. A deactivated account (is_active false) can't log in.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.schemas import ChangePasswordRequest, LoginRequest, SignUpRequest, TokenResponse
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession
from src.core.exceptions import (
    BadRequestException,
    ConflictException,
    UnauthenticatedException,
    UnauthorizedException,
)
from src.core.security import create_access_token, hash_password, verify_password
from src.identity.models import User
from src.identity.repositories import UserRepository
from src.identity.schemas import UserResponse


class AuthService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)

    def _token(self, user: User) -> TokenResponse:
        return TokenResponse(access_token=create_access_token(user, self.settings))

    async def signup(self, body: SignUpRequest) -> TokenResponse:
        if not self.settings.allow_signup:
            raise UnauthorizedException("a criação de contas está fechada")
        username, email = body.username.lower(), body.email.lower().strip()
        domains = [d.lower().lstrip("@") for d in self.settings.signup_domains]
        if domains and email.rsplit("@", 1)[1] not in domains:
            raise UnauthorizedException(f"só emails de {', '.join(domains)} podem criar conta")
        if await self.users.get_by_username(username):
            raise ConflictException("esse username já existe")
        if await self.users.get_by_email(email):
            raise ConflictException("esse email já tem conta")
        user = User(
            username=username,
            email=email,
            full_name=body.full_name.strip(),
            password_hash=hash_password(body.password),
        )
        self.users.add(user)
        await self.db.commit()
        return self._token(user)

    async def login(self, body: LoginRequest) -> TokenResponse:
        user = await self.users.get_by_login(body.username.lower().strip())
        if not user or not verify_password(user.password_hash, body.password):
            raise UnauthenticatedException("username ou palavra-passe errados")
        if not user.is_active:
            raise UnauthorizedException("esta conta está desativada")
        return self._token(user)

    def me(self, user: User) -> UserResponse:
        return UserResponse.model_validate(user)

    async def change_password(self, user: User, body: ChangePasswordRequest) -> None:
        if not verify_password(user.password_hash, body.password):
            raise BadRequestException("a palavra-passe atual está errada")
        user.password_hash = hash_password(body.new_password)
        await self.db.commit()


def get_auth_service(db: DbSession, settings: SettingsDep) -> AuthService:
    return AuthService(db, settings)
