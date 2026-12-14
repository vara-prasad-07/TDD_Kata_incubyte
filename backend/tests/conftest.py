"""Isolated PostgreSQL and HTTP client for authentication integration tests."""

import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.db import Base, get_db
from app.db.connection import create_db_engine
from app.models import Event, User
from app.security import create_access_token, get_jwt_settings
from main import app
from app.services.mail import get_sender


@pytest.fixture
def empty_api(monkeypatch):
    # Tests use a disposable key, never the application's signing key.
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-signing-key-" + uuid4().hex)
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "30")
    monkeypatch.setenv("LOCAL_EMAIL_VERIFICATION", "on")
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
            sessions = sessionmaker(bind=bound, expire_on_commit=False)

            def test_db():
                with sessions() as session:
                    try:
                        yield session
                    except Exception:
                        session.rollback()
                        raise

            app.dependency_overrides[get_db] = test_db
            outbox = []
            app.dependency_overrides[get_sender] = lambda: lambda *msg: outbox.append(msg)
            with TestClient(app) as client:
                client.outbox = outbox
                yield client, sessions, bound, schema
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_sender, None)
            with engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        engine.dispose()


@pytest.fixture
def auth_api(empty_api):
    client, sessions, bound, _ = empty_api
    Base.metadata.create_all(bound)
    return client, sessions


@pytest.fixture
def seats_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        admin = User(email="admin@example.com", password_hash="unused", is_admin=True)
        event = Event(
            event_code="MORE-SEATS",
            name="Conference",
            venue="City Hall",
            category="conference",
            starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ticket_price="19.95",
            seats_available=5,
        )
        session.add_all([admin, event])
        session.flush()
        admin_id, event_id = admin.id, event.id
    token = create_access_token(admin_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, admin_id, event_id
