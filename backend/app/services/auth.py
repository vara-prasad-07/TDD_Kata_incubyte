"""Account creation and credential storage."""

from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User
from app.schemas.auth import LoginRequest, PasswordChange, RegisterRequest


password_hasher = PasswordHash.recommended()
# Unknown emails still pay the password-verification cost to reduce timing leaks.
dummy_password_hash = password_hasher.hash("dummy password used only for timing")


class EmailAlreadyRegisteredError(Exception):
    """The normalized email already belongs to an account."""


def authenticate_user(session: Session, login: LoginRequest) -> User | None:
    user = session.scalar(select(User).where(User.email == str(login.email)))
    hashed = user.password_hash if user is not None else dummy_password_hash
    verified = matches_password(login.password.get_secret_value(), hashed)
    return user if user is not None and verified else None


def matches_password(password: str, hashed: str) -> bool:
    try:
        return password_hasher.verify(password, hashed)
    except (HashVerificationError, UnknownHashError):
        # Corrupt or unsupported stored hashes must never authenticate a user.
        password_hasher.verify(password, dummy_password_hash)
        return False


def change_password(session: Session, user: User, change: PasswordChange) -> int | None:
    if not matches_password(
        change.current_password.get_secret_value(), user.password_hash
    ):
        return None
    # Competing updates cannot both replace the same verified password.
    version = session.scalar(
        update(User)
        .where(User.id == user.id, User.session_version == user.session_version)
        .values(
            password_hash=password_hasher.hash(change.new_password.get_secret_value()),
            session_version=User.session_version + 1,
        )
        .returning(User.session_version)
    )
    session.commit()
    return version


def register_user(session: Session, registration: RegisterRequest) -> User:
    user = User(
        email=str(registration.email),
        password_hash=password_hasher.hash(registration.password.get_secret_value()),
        is_admin=False,
        email_verified_at=None,
    )
    session.add(user)
    try:
        # The unique constraint arbitrates concurrent requests; a precheck cannot.
        session.flush()
    except IntegrityError as error:
        session.rollback()
        if (
            getattr(error.orig, "sqlstate", None) == "23505"
            and getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            == "users_email_key"
        ):
            raise EmailAlreadyRegisteredError from None
        raise
    return user
