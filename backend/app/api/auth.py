"""Public authentication and authenticated current-account endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.api.dependencies import get_current_user, get_jwt_config
from app.models import User
from app.schemas.auth import (
    CurrentUserResponse, LoginRequest, RegisterRequest, TokenResponse, UserResponse,
)
from app.security import JwtSettings, create_access_token
from app.services.auth import EmailAlreadyRegisteredError, authenticate_user, register_user


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get(
    "/me",
    response_model=CurrentUserResponse,
    responses={
        401: {"description": "Missing or invalid authentication token"},
        503: {"description": "Authentication is not configured"},
    },
)
def current_account(
    user: Annotated[User, Depends(get_current_user)],
    response: Response,
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return user


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Email already registered"}},
)
def register(
    registration: RegisterRequest,
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return register_user(session, registration)
    except EmailAlreadyRegisteredError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered."
        ) from None


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={
        401: {"description": "Invalid email or password"},
        503: {"description": "Authentication is not configured"},
    },
)
def login(
    credentials: LoginRequest,
    response: Response,
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[JwtSettings, Depends(get_jwt_config)],
):
    user = authenticate_user(session, credentials)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return TokenResponse(
        access_token=create_access_token(user.id, settings),
        expires_in=settings.access_token_expire_minutes * 60,
    )
