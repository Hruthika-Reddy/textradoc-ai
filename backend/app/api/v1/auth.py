"""Authentication endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from app.api.cookies import REFRESH_COOKIE, clear_auth_cookies, set_auth_cookies
from app.api.deps import (
    AuthServiceDep,
    CurrentUser,
    SettingsDep,
    client_info,
    rate_limit,
    require_csrf,
)
from app.core.errors import AuthenticationError
from app.schemas.auth import (
    LoginRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    RegisterRequest,
    TokenResponse,
)
from app.schemas.common import MessageResponse, error_responses
from app.schemas.user import UserRead, UserUpdate
from app.services.auth import AuthResult

router = APIRouter(prefix="/auth", tags=["auth"])

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)]


def _token_response(result: AuthResult) -> TokenResponse:
    return TokenResponse(
        access_token=result.tokens.access_token,
        expires_at=result.tokens.access_expires_at,
        user=UserRead.model_validate(result.user),
    )


@router.post(
    "/register",
    dependencies=[Depends(rate_limit("register"))],
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409, 422),
    summary="Create an account (and a personal workspace)",
)
async def register(body: RegisterRequest, service: AuthServiceDep) -> UserRead:
    user = await service.register(
        email=body.email, password=body.password, full_name=body.full_name
    )
    return UserRead.model_validate(user)


@router.post(
    "/login",
    responses=error_responses(401, 422),
    summary="Sign in",
    dependencies=[Depends(rate_limit("login"))],
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    service: AuthServiceDep,
    settings: SettingsDep,
) -> TokenResponse:
    result = await service.login(
        email=body.email, password=body.password, client=client_info(request)
    )
    set_auth_cookies(response, result.tokens, settings)
    return _token_response(result)


@router.post(
    "/refresh",
    dependencies=[Depends(require_csrf)],
    responses=error_responses(401, 403),
    summary="Rotate the refresh cookie and get a new access token",
)
async def refresh(
    request: Request,
    response: Response,
    service: AuthServiceDep,
    settings: SettingsDep,
    refresh_token: RefreshCookie = None,
) -> TokenResponse:
    if not refresh_token:
        raise AuthenticationError("Missing refresh token.")
    result = await service.refresh(refresh_token, client=client_info(request))
    set_auth_cookies(response, result.tokens, settings)
    return _token_response(result)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="End the current session")
async def logout(
    response: Response,
    service: AuthServiceDep,
    settings: SettingsDep,
    refresh_token: RefreshCookie = None,
) -> None:
    # No CSRF check: forcing someone to log out is harmless, and logout must keep
    # working even when the CSRF cookie is already gone.
    await service.logout(refresh_token)
    clear_auth_cookies(response, settings)


@router.get("/me", responses=error_responses(401), summary="The signed-in user")
async def me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)


@router.patch(
    "/me",
    responses=error_responses(401, 403, 422),
    summary="Update my profile (name)",
)
async def update_me(body: UserUpdate, user: CurrentUser, service: AuthServiceDep) -> UserRead:
    updated = await service.update_profile(user, full_name=body.full_name)
    return UserRead.model_validate(updated)


@router.post(
    "/password-reset/request",
    dependencies=[Depends(rate_limit("password_reset"))],
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(422),
    summary="Email a password reset link",
)
async def request_password_reset(
    body: PasswordResetRequest, service: AuthServiceDep
) -> MessageResponse:
    await service.request_password_reset(body.email)
    return MessageResponse(message="If that email is registered, a reset link has been sent.")


@router.post(
    "/password-reset/confirm",
    responses=error_responses(400, 422),
    summary="Set a new password with a reset token",
)
async def confirm_password_reset(
    body: PasswordResetConfirm, service: AuthServiceDep
) -> MessageResponse:
    await service.reset_password(token=body.token, new_password=body.new_password)
    return MessageResponse(message="Password updated. Please sign in again.")
