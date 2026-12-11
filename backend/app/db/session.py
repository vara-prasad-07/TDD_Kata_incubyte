"""Session factory and a request-scoped dependency for future FastAPI routes."""

from collections.abc import Generator

from sqlalchemy.orm import Session, sessionmaker

from .connection import engine


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """Yield one session; callers commit transactions explicitly.

    Roll back on failure and always close, including any uncommitted transaction.
    Keeping commits in the service layer allows booking and seat updates to be
    committed atomically before a response is returned.
    """
    with SessionLocal() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise
