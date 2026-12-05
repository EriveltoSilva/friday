"""Accounts and login.

POST /auth/signup       {username, email, full_name, password} -> {access_token}
POST /auth/token        {username, password}  (username or email) -> {access_token}
GET  /auth/me                                         -> the logged-in user
PUT  /auth/me/password  {password, new_password}      -> 204

The token is a JWT (HS256, JWT_SECRET) the web keeps and sends back as
`Authorization: Bearer ...`. Its claims (sub, username, full_name, role)
are what the frontend shows without asking again. Passwords are stored as
argon2 hashes. SSO (Entra ID) will replace the password form later; the
token and everything after it stay the same (accounts are matched by email).

Who can sign up: `allow_signup`, and an email in `signup_domains` when that
list isn't empty. A deactivated account (is_active false) can't log in, and
its tokens stop working at once. `ensure_admin()` creates the admin from
ASSISTANT_ADMIN_* at start-up.
"""

import datetime as dt
import secrets
import uuid
from functools import lru_cache
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from assistant.config import Settings, get_settings
from assistant.db import User, get_db, get_sessionmaker

router = APIRouter(prefix="/auth", tags=["auth"])
hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


@lru_cache
def _random_secret() -> str:
    print("aviso: falta JWT_SECRET no .env; as sessões não sobrevivem a um reinício")
    return secrets.token_urlsafe(48)


def jwt_secret(settings: Settings) -> str:
    return settings.jwt_secret.get_secret_value() if settings.jwt_secret else _random_secret()


EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class SignUp(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    email: str = Field(max_length=254, pattern=EMAIL)
    full_name: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=8, max_length=256)


class NewPassword(BaseModel):
    password: str
    new_password: str = Field(min_length=8, max_length=256)


class Login(BaseModel):
    username: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class Me(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: str


def make_token(user: User, settings: Settings) -> Token:
    claims = {
        "sub": str(user.id),
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "exp": dt.datetime.now(dt.UTC) + dt.timedelta(days=settings.jwt_days),
    }
    return Token(access_token=jwt.encode(claims, jwt_secret(settings), algorithm="HS256"))


def current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Dependency: the user the request's token belongs to (401 otherwise)."""
    if not creds:
        raise HTTPException(401, "sessão necessária")
    try:
        claims = jwt.decode(creds.credentials, jwt_secret(settings), algorithms=["HS256"])
        user = db.get(User, uuid.UUID(claims["sub"]))
    except (jwt.InvalidTokenError, KeyError, ValueError) as e:
        raise HTTPException(401, "sessão inválida ou expirada") from e
    if not user or not user.is_active:
        raise HTTPException(401, "conta inexistente ou desativada")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


@router.post("/signup", status_code=201)
def signup(
    body: SignUp,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> Token:
    if not settings.allow_signup:
        raise HTTPException(403, "a criação de contas está fechada")
    username, email = body.username.lower(), body.email.lower().strip()
    domains = [d.lower().lstrip("@") for d in settings.signup_domains]
    if domains and email.rsplit("@", 1)[1] not in domains:
        raise HTTPException(403, f"só emails de {', '.join(domains)} podem criar conta")
    if db.scalar(select(User).where(User.username == username)):
        raise HTTPException(409, "esse username já existe")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "esse email já tem conta")
    user = User(
        username=username,
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hasher.hash(body.password),
    )
    db.add(user)
    db.commit()
    return make_token(user, settings)


@router.post("/token")
def login(
    body: Login,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> Token:
    login = body.username.lower().strip()
    user = db.scalar(select(User).where(or_(User.username == login, User.email == login)))
    try:
        if not user:
            raise VerifyMismatchError
        hasher.verify(user.password_hash, body.password)
    except VerifyMismatchError as e:
        raise HTTPException(401, "username ou palavra-passe errados") from e
    if not user.is_active:
        raise HTTPException(403, "esta conta está desativada")
    return make_token(user, settings)


@router.get("/me")
def me(user: CurrentUser) -> Me:
    return Me(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
    )


@router.put("/me/password", status_code=204)
def change_password(
    body: NewPassword, user: CurrentUser, db: Annotated[Session, Depends(get_db)]
) -> None:
    try:
        hasher.verify(user.password_hash, body.password)
    except VerifyMismatchError as e:
        raise HTTPException(400, "a palavra-passe atual está errada") from e
    user.password_hash = hasher.hash(body.new_password)
    db.commit()


def ensure_admin(settings: Settings) -> None:
    """Create the admin from ASSISTANT_ADMIN_* if it doesn't exist yet (at start-up)."""
    if not (settings.admin_username and settings.admin_email and settings.admin_password):
        return
    with get_sessionmaker()() as db:
        username = settings.admin_username.lower()
        if db.scalar(select(User).where(User.username == username)):
            return
        db.add(
            User(
                username=username,
                email=settings.admin_email.lower(),
                full_name=settings.admin_full_name,
                password_hash=hasher.hash(settings.admin_password.get_secret_value()),
                role="admin",
            )
        )
        db.commit()
        print(f"conta de administrador criada: {username}")
