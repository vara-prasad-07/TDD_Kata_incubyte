"""Isolated PostgreSQL and HTTP client for authentication integration tests."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.db import Base, get_db
from app.db.connection import create_db_engine
import app.models  # Register all tables before creating the test schema.
from main import app


@pytest.fixture
def auth_api(monkeypatch):
    # Tests use a disposable key, never the application's signing key.
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-signing-key-" + uuid4().hex)
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "30")
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")
    engine = create_db_engine(url)
    schema = f"test_auth_{uuid4().hex}"
    try:
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        bound = engine.execution_options(schema_translate_map={None: schema})
        try:
            Base.metadata.create_all(bound)
            sessions = sessionmaker(bind=bound, expire_on_commit=False)

            def test_db():
                with sessions() as session:
                    try:
                        yield session
                    except Exception:
                        session.rollback()
                        raise

            app.dependency_overrides[get_db] = test_db
            with TestClient(app) as client:
                yield client, sessions
        finally:
            app.dependency_overrides.pop(get_db, None)
            with engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        engine.dispose()
