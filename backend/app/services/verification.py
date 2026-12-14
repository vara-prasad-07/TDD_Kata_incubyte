"""Single-use email codes. All writers lock the account before reading challenges."""

from datetime import datetime, timedelta, timezone
import hmac
import secrets

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import EmailVerification as Challenge, User
from app.security import JwtSettings
from app.services.auth import password_hasher

LIFETIME = timedelta(minutes=5)


def digest(settings: JwtSettings, context: str, value: str):
    return hmac.digest(
        settings.secret_key.encode(), f"irl-email:{context}:{value}".encode(), "sha256"
    ).hex()


def locked_user(db: Session, email: str):
    return db.scalar(select(User).where(User.email == email).with_for_update())


def issue(db: Session, user: User, purpose: str, source: str, settings: JwtSettings):
    ip = digest(settings, "ip", source)
    # Serialize per-source limits even across workers and concurrent signups.
    db.execute(select(func.pg_advisory_xact_lock(int(ip[:15], 16))))
    now = datetime.now(timezone.utc)
    recent = Challenge.created_at > now - timedelta(minutes=15)
    sent, last = db.execute(
        select(
            func.count(),
            func.max(Challenge.created_at).filter(Challenge.purpose == purpose),
        ).where(Challenge.user_id == user.id, recent)
    ).one()
    if sent >= 5 or (last and now - last < timedelta(seconds=30)):
        return None
    if (
        db.scalar(
            select(func.count())
            .select_from(Challenge)
            .where(Challenge.source_hash == ip, recent)
        )
        >= 30
    ):
        return None
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(
        Challenge(
            user_id=user.id,
            purpose=purpose,
            session_version=user.session_version,
            created_at=now,
            expires_at=now + LIFETIME,
            source_hash=ip,
            code_hash=digest(settings, f"{purpose}:{user.id}", code),
        )
    )
    db.flush()
    return code


def latest(db, user, purpose):
    if user is None:
        return None
    row = db.scalar(
        select(Challenge)
        .where(Challenge.user_id == user.id, Challenge.purpose == purpose)
        .order_by(Challenge.id.desc())
        .limit(1)
    )
    if (
        row is None
        or row.session_version != user.session_version
        or row.expires_at <= datetime.now(timezone.utc)
    ):
        return None
    return row


def consume(db, user, purpose, code, settings):
    row = latest(db, user, purpose)
    if row is None or row.used_at or row.attempts >= 5:
        return None
    expected = digest(settings, f"{purpose}:{user.id}", code)
    if not hmac.compare_digest(row.code_hash, expected):
        row.attempts += 1
        db.commit()
        return None
    row.used_at = datetime.now(timezone.utc)
    if purpose == "signup":
        user.email_verified_at = row.used_at
        db.commit()
        return user
    token = secrets.token_urlsafe(32)
    row.grant_hash = digest(settings, "grant", token)
    row.expires_at = row.used_at + LIFETIME
    db.commit()
    return token


def reset_password(db, details, settings):
    user = locked_user(db, details.email)
    row = latest(db, user, "reset")
    token = digest(settings, "grant", details.reset_token.get_secret_value())
    if (
        row is None
        or not row.grant_hash
        or not hmac.compare_digest(row.grant_hash, token)
    ):
        return False
    row.grant_hash = None
    user.password_hash = password_hasher.hash(details.new_password.get_secret_value())
    user.session_version += 1
    # Recovery also lets a mailbox owner reclaim a pending signup safely.
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(timezone.utc)
    db.commit()
    return True
