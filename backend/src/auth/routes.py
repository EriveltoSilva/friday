"""POST /auth/signup       {username, email, full_name, password} -> {access_token}
POST /auth/token        {username, password}  (username or email) -> {access_token}
GET  /auth/me                                         -> the logged-in user
PUT  /auth/me/password  {password, new_password}      -> 204
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from src.auth.schemas import ChangePasswordRequest, LoginRequest, SignUpRequest, TokenResponse
from src.auth.services import AuthService, get_auth_service
from src.core.security import CurrentUser
from src.identity.schemas import UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])
Service = Annotated[AuthService, Depends(get_auth_service)]


@router.post("/signup", status_code=201)
async def signup(body: SignUpRequest, service: Service) -> TokenResponse:
    return await service.signup(body)


@router.post("/token")
async def login(body: LoginRequest, service: Service) -> TokenResponse:
    return await service.login(body)


@router.get("/me")
async def me(user: CurrentUser, service: Service) -> UserResponse:
    return service.me(user)


@router.put("/me/password", status_code=204)
async def change_password(body: ChangePasswordRequest, user: CurrentUser, service: Service) -> None:
    await service.change_password(user, body)
