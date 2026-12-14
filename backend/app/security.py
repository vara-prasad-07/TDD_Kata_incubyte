"""JWT signing and verification with an explicit algorithm and required claims."""

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import jwt
from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "ticket-booking-api"
JWT_AUDIENCE = "ticket-booking-client"


@dataclass(frozen=True)
class JwtSettings:
    secret_key: str = field(repr=False)
    access_token_expire_minutes: int = 30

    def __post_init__(self):
        if len(self.secret_key.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 bytes.")
        if not 1 <= self.access_token_expire_minutes <= 1440:
            raise ValueError("JWT token lifetime must be between 1 and 1440 minutes.")


def email_verification_required() -> bool:
    """Only an explicitly local API with a local database may omit email."""
    host = os.getenv("PGHOST", "localhost").lower()
    local_db = host in {"localhost", "127.0.0.1", "::1"} or (
        host == "db" and os.getenv("PGDATABASE") == "irl_demo"
    )
    return not (
        os.getenv("APP_ENV", "").strip().lower() == "local"
        and local_db
        and not os.getenv("VERCEL")
        and os.getenv("LOCAL_EMAIL_VERIFICATION", "off").strip().lower() == "off"
    )


def get_jwt_settings() -> JwtSettings:
    return JwtSettings(
        secret_key=os.getenv("JWT_SECRET_KEY", ""),
        access_token_expire_minutes=int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "30")),
    )


def create_access_token(user_id: int, settings: JwtSettings, session_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "session_version": session_version,
            "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "jti": uuid4().hex,
        },
        settings.secret_key,
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str, settings: JwtSettings) -> dict:
    payload = jwt.decode(
        token,
        settings.secret_key,
        algorithms=[JWT_ALGORITHM],
        issuer=JWT_ISSUER,
        audience=JWT_AUDIENCE,
        options={"require": ["sub", "iat", "exp", "iss", "aud", "jti"]},
    )
    subject = payload["sub"]
    # User IDs are positive PostgreSQL INTEGERs. Reject malformed subjects before SQL.
    if (
        not isinstance(subject, str)
        or not subject.isascii()
        or not subject.isdecimal()
        or len(subject) > 10
        or not 1 <= int(subject) <= 2_147_483_647
    ):
        raise jwt.InvalidTokenError("Invalid token subject.")
    return payload
