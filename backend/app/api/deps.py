from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    decode_access_token,
    verify_csrf_tokens,
)
from app.models import User


@dataclass
class AuthContext:
    user: User | None
    jwt_csrf: str | None


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def get_auth_context(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthContext:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return AuthContext(user=None, jwt_csrf=None)
    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        return AuthContext(user=None, jwt_csrf=None)
    user = db.get(User, str(payload["sub"]))
    if user is None or not user.is_active:
        return AuthContext(user=None, jwt_csrf=None)
    return AuthContext(user=user, jwt_csrf=payload.get("csrf"))


def get_optional_user(ctx: AuthContext = Depends(get_auth_context)) -> User | None:
    return ctx.user


def get_current_user(ctx: AuthContext = Depends(get_auth_context)) -> User:
    if ctx.user is None:
        raise AppError(
            status_code=401,
            code="UNAUTHORIZED",
            message="Sesi login diperlukan untuk mengakses sumber daya ini.",
        )
    return ctx.user


def require_csrf(request: Request, ctx: AuthContext = Depends(get_auth_context)) -> None:
    """Enforces Double-Submit + JWT-bound CSRF validation on authenticated mutating requests."""
    if ctx.user is None:
        return
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    header_token = request.headers.get(CSRF_HEADER_NAME)
    if not verify_csrf_tokens(cookie_token, header_token, ctx.jwt_csrf):
        raise AppError(
            status_code=403,
            code="CSRF_ERROR",
            message="Token keamanan CSRF tidak valid atau hilang. Muat ulang halaman lalu coba lagi.",
        )


def require_authenticated_mutation(
    user: User = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> User:
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Akses ditolak. Fitur ini khusus administrator.",
        )
    return user


def require_admin_mutation(
    user: User = Depends(require_admin),
    _: None = Depends(require_csrf),
) -> User:
    return user
