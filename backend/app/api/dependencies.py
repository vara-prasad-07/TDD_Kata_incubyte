"""Reusable dependencies for bearer authentication on protected APIs."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import User
from app.security import JwtSettings, decode_access_token, get_jwt_settings, email_verification_required


bearer = HTTPBearer(auto_error=False)


def get_jwt_config() -> JwtSettings:
    try:
        return get_jwt_settings()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        ) from None


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[JwtSettings, Depends(get_jwt_config)],
) -> User:
    failure = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise failure
    try:
        payload = decode_access_token(credentials.credentials, settings)
    except InvalidTokenError:
        raise failure from None
    user = session.get(User, int(payload["sub"]))
    # Tokens issued before migration 005 belong to the initial session version.
    if (
        user is None
        or (user.email_verified_at is None and email_verification_required())
        or payload.get("session_version", 0) != user.session_version
    ):
        raise failure
    return user


def get_current_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required."
        )
    return user
