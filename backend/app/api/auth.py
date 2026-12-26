from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    get_auth_context,
    get_client_ip,
    require_authenticated_mutation,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    create_access_token,
    generate_csrf_token,
    verify_password,
)
from app.models import User
from app.schemas.schemas import AuthResponse, LoginRequest, UserPublic

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _to_user_public(user: User) -> UserPublic:
    return UserPublic(
        id=user.id,
        email=user.email,
        nim=user.nim,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


def _set_auth_cookies(response: Response, token: str, csrf_token: str) -> None:
    settings = get_settings()
    max_age = settings.access_token_expire_minutes * 60
    samesite = settings.cookie_samesite.lower()
    if samesite not in {"lax", "strict", "none"}:
        samesite = "lax"

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=samesite,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=samesite,
        path="/",
    )


@router.post("/login", response_model=AuthResponse)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check(
        f"login:{client_ip}",
        max_requests=settings.login_rate_limit_per_min,
        window_seconds=60,
    )
    if not allowed:
        raise AppError(
            status_code=429,
            code="RATE_LIMITED",
            message=f"Terlalu banyak percobaan masuk. Coba lagi dalam {retry_after} detik.",
            details={"retry_after_seconds": retry_after},
            headers={"Retry-After": str(retry_after)},
        )

    identifier = body.identifier.strip()
    user = db.scalar(
        select(User).where(
            or_(User.email == identifier.lower(), User.nim == identifier)
        )
    )
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise AppError(
            status_code=401,
            code="UNAUTHORIZED",
            message="NIM/email atau kata sandi tidak sesuai.",
        )

    csrf_token = generate_csrf_token()
    token = create_access_token(subject=user.id, role=user.role, csrf_token=csrf_token)
    _set_auth_cookies(response, token, csrf_token)
    return AuthResponse(user=_to_user_public(user), csrf_token=csrf_token)


@router.post("/logout")
def logout(
    response: Response,
    _user: User = Depends(require_authenticated_mutation),
):
    settings = get_settings()
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite.lower(),
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite.lower(),
    )
    return {"message": "Berhasil keluar."}


@router.get("/me", response_model=AuthResponse)
def me(ctx: AuthContext = Depends(get_auth_context)):
    if ctx.user is None:
        return AuthResponse(user=None, csrf_token=None)
    return AuthResponse(user=_to_user_public(ctx.user), csrf_token=ctx.jwt_csrf)
