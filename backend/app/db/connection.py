"""Database configuration and the application's shared SQLAlchemy engine."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Engine, URL, create_engine
from sqlalchemy.engine import make_url


BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env", override=False)


# URL.create safely handles passwords containing characters such as @ and /.
def database_url() -> str | URL:
    # Keep URL-first behavior for existing deployments and Docker.
    mode = os.getenv("APP_ENV", "auto").strip().lower()
    if mode not in {"local", "production", "auto"}:
        raise ValueError("APP_ENV must be local, production or auto")
    url = os.getenv("DATABASE_URL")
    if mode == "production" and not url:
        raise ValueError("Production requires DATABASE_URL")
    if mode != "local" and url:
        return url
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=os.getenv("PGDATABASE", "tickets"),
    )


DATABASE_URL = database_url()


def create_db_engine(database_url: str | URL) -> Engine:
    """Build an engine; connections open lazily on first database access."""
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise ValueError("Only PostgreSQL database URLs are supported.")
    # Use psycopg 3 even when supplied a plain postgresql:// URL.
    url = url.set(drivername="postgresql+psycopg")
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})


engine = create_db_engine(DATABASE_URL)
