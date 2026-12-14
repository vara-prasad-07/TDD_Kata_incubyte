"""Public authentication and authenticated current-account endpoints."""

from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.api.dependencies import get_current_user, get_jwt_config
from app.models import User
from app.schemas.auth import (
    CurrentUserResponse,
    EmailCode,
    EmailRequest,
    ResetPassword,
    LoginRequest,
    PasswordChange,
    PasswordCheck,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.security import JwtSettings, create_access_token, email_verification_required
from app.services.auth import (
    EmailAlreadyRegisteredError,
    authenticate_user,
    change_password,
    matches_password,
    register_user,
)
from app.services.mail import Sender, deliver, get_sender
from app.services.verification import consume, issue, locked_user, reset_password

DB = Annotated[Session, Depends(get_db)]
Mail = Annotated[Sender | None, Depends(get_sender)]
Settings = Annotated[JwtSettings, Depends(get_jwt_config)]


def require_codes():
    if not email_verification_required():
        raise HTTPException(404, "Email verification is disabled in the local demo.")


def source(request: Request):
    return request.client.host if request.client else "unknown"


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/options")
def auth_options(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"email_verification": email_verification_required()}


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
    responses={
        409: {"description": "Email already registered"},
        503: {"description": "Email unavailable"},
    },
)
def register(
    registration: RegisterRequest,
    session: DB,
    request: Request,
    sender: Mail,
    settings: Settings,
):
    try:
        user = register_user(session, registration)
        if not email_verification_required():
            session.commit()
            return UserResponse.model_validate(user).model_copy(
                update={"verification_required": False}
            )
        code = issue(session, user, "signup", source(request), settings)
        if not code:
            raise HTTPException(429, "Too many requests. Try again later.")
        if not deliver(sender, user.email, "signup", code):
            raise HTTPException(
                503, "Could not send the verification email. Please try again."
            )
        session.commit()
        return user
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
    if user.email_verified_at is None and email_verification_required():
        raise HTTPException(403, "Verify your email before signing in.")
    return issue_token(response, user.id, user.session_version, settings)


def issue_token(response: Response, user_id: int, version: int, settings: JwtSettings):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return TokenResponse(
        access_token=create_access_token(user_id, settings, version),
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/password/verify", status_code=204, response_class=Response)
def verify_current_password(
    details: PasswordCheck,
    user: Annotated[User, Depends(get_current_user)],
):
    if not matches_password(
        details.current_password.get_secret_value(), user.password_hash
    ):
        raise HTTPException(400, "Current password is incorrect.")
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.put("/password", response_model=TokenResponse)
def update_password(
    details: PasswordChange,
    response: Response,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[JwtSettings, Depends(get_jwt_config)],
):
    version = change_password(session, user, details)
    if version is None:
        raise HTTPException(400, "Current password is incorrect.")
    return issue_token(response, user.id, version, settings)


def request_code(email, purpose, request, session, sender, settings, tasks):
    user = locked_user(session, email)
    if user and (purpose == "reset" or user.email_verified_at is None):
        code = issue(session, user, purpose, source(request), settings)
        if code:
            tasks.add_task(deliver, sender, email, purpose, code)
    session.commit()
    return {"detail": "If eligible, you will receive a code shortly."}


@router.post("/resend-code", dependencies=[Depends(require_codes)], status_code=202)
def resend(
    details: EmailRequest,
    request: Request,
    session: DB,
    sender: Mail,
    settings: Settings,
    tasks: BackgroundTasks,
):
    return request_code(
        details.email, "signup", request, session, sender, settings, tasks
    )


@router.post("/forgot-password", dependencies=[Depends(require_codes)], status_code=202)
def forgot(
    details: EmailRequest,
    request: Request,
    session: DB,
    sender: Mail,
    settings: Settings,
    tasks: BackgroundTasks,
):
    return request_code(
        details.email, "reset", request, session, sender, settings, tasks
    )


@router.post(
    "/verify-email", dependencies=[Depends(require_codes)], response_model=TokenResponse
)
def verify_email(
    details: EmailCode, response: Response, session: DB, settings: Settings
):
    user = locked_user(session, details.email)
    if not consume(session, user, "signup", details.code, settings):
        raise HTTPException(
            400, "Invalid or expired code. Try again or request a new one."
        )
    return issue_token(response, user.id, user.session_version, settings)


@router.post("/verify-reset-code", dependencies=[Depends(require_codes)])
def verify_reset(
    details: EmailCode, response: Response, session: DB, settings: Settings
):
    user = locked_user(session, details.email)
    token = consume(session, user, "reset", details.code, settings)
    if not token:
        raise HTTPException(
            400, "Invalid or expired code. Try again or request a new one."
        )
    response.headers["Cache-Control"] = "no-store"
    return {"reset_token": token}


@router.post(
    "/reset-password",
    dependencies=[Depends(require_codes)],
    status_code=204,
    response_class=Response,
)
def reset(
    details: ResetPassword,
    session: DB,
    settings: Settings,
    sender: Mail,
    tasks: BackgroundTasks,
):
    if not reset_password(session, details, settings):
        raise HTTPException(400, "Reset authorization expired. Request another code.")
    tasks.add_task(deliver, sender, details.email, "changed")
