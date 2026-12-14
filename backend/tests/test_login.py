"""Login and bearer authentication, including invalid and expired tokens."""

import os
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user
from app.models import User
from app.security import create_access_token, decode_access_token, get_jwt_settings
from app.services import auth as auth_service
from main import app


PASSWORD = "a sufficiently long password"


def register(client):
    response = client.post("/api/auth/register", json={
        "email": "guest@example.com", "password": PASSWORD,
    })
    assert response.status_code == 201
    assert client.post("/api/auth/verify-email", json={
        "email": "guest@example.com", "code": client.outbox[-1][2],
    }).status_code == 200
    return response.json()["id"]


def test_login_verifies_database_password_and_issues_expiring_token(auth_api):
    client, sessions = auth_api
    user_id = register(client)
    before = int(datetime.now(timezone.utc).timestamp())
    response = client.post("/api/auth/login", json={
        "email": "  GUEST@Example.COM  ", "password": PASSWORD,
    })
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 1800
    payload = decode_access_token(body["access_token"], get_jwt_settings())
    assert payload["sub"] == str(user_id)
    assert payload["iat"] >= before
    assert payload["exp"] - payload["iat"] == 1800
    assert not {"password", "password_hash", "email", "is_admin"} & payload.keys()
    with sessions() as session:
        assert session.get(User, user_id).is_admin is False


@pytest.mark.parametrize("email,password", [
    ("missing@example.com", PASSWORD), ("guest@example.com", "wrong"),
])
def test_invalid_credentials_return_same_401_without_token(auth_api, email, password):
    client, _ = auth_api
    register(client)
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Invalid email or password."}


@pytest.mark.parametrize("payload", [
    {}, {"email": "guest@example.com"}, {"password": PASSWORD},
    {"email": "invalid", "password": PASSWORD},
    {"email": "guest@example.com", "password": ""},
    {"email": "guest@example.com", "password": "x" * 129},
    {"email": "guest@example.com", "password": None},
    {"email": "guest@example.com", "password": 12345},
    {"email": "guest@example.com", "password": PASSWORD, "is_admin": True},
])
def test_invalid_login_payload_returns_safe_422(auth_api, payload):
    client, _ = auth_api
    response = client.post("/api/auth/login", json=payload)
    assert response.status_code == 422
    assert PASSWORD not in response.text
    assert all("input" not in item for item in response.json()["detail"])


def test_unknown_email_still_verifies_a_hash(auth_api, monkeypatch):
    client, _ = auth_api
    calls = []
    original = auth_service.password_hasher.verify

    def verify(password, hashed):
        calls.append(hashed)
        return original(password, hashed)

    monkeypatch.setattr(auth_service.password_hasher, "verify", verify)
    assert client.post("/api/auth/login", json={
        "email": "missing@example.com", "password": PASSWORD,
    }).status_code == 401
    assert len(calls) == 1


def test_bad_stored_hash_fails_closed(auth_api):
    client, sessions = auth_api
    user_id = register(client)
    with sessions.begin() as session:
        session.get(User, user_id).password_hash = "invalid-hash"
    assert client.post("/api/auth/login", json={
        "email": "guest@example.com", "password": PASSWORD,
    }).status_code == 401


@pytest.fixture
def protected_client(auth_api):
    # Exercise the reusable dependency without adding a production test endpoint.
    protected = FastAPI()
    protected.dependency_overrides.update(app.dependency_overrides)

    @protected.get("/protected")
    def protected_route(user=Depends(get_current_user)):
        return {"id": user.id, "is_admin": user.is_admin}

    with TestClient(protected) as client:
        yield client


def test_token_authentication_reads_current_user_from_database(auth_api, protected_client):
    client, sessions = auth_api
    user_id = register(client)
    token = client.post("/api/auth/login", json={
        "email": "guest@example.com", "password": PASSWORD,
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert protected_client.get("/protected", headers=headers).json() == {
        "id": user_id, "is_admin": False,
    }
    with sessions.begin() as session:
        session.get(User, user_id).is_admin = True
    assert protected_client.get("/protected", headers=headers).json()["is_admin"] is True
    with sessions.begin() as session:
        session.delete(session.get(User, user_id))
    assert protected_client.get("/protected", headers=headers).status_code == 401


@pytest.mark.parametrize("kind", [
    "missing", "wrong_scheme", "malformed", "bad_signature", "expired",
    "missing_exp", "wrong_algorithm", "bad_subject", "wrong_audience", "wrong_issuer",
])
def test_invalid_bearer_tokens_return_401(auth_api, protected_client, kind):
    client, _ = auth_api
    user_id = register(client)
    settings = get_jwt_settings()
    payload = decode_access_token(create_access_token(user_id, settings), settings)
    key = os.environ["JWT_SECRET_KEY"]
    algorithm = "HS256"
    if kind == "bad_signature":
        key = "another-signing-key-that-is-long-enough"
    elif kind == "expired":
        payload["iat"] = datetime.now(timezone.utc) - timedelta(hours=2)
        payload["exp"] = datetime.now(timezone.utc) - timedelta(hours=1)
    elif kind == "missing_exp":
        payload.pop("exp")
    elif kind == "wrong_algorithm":
        algorithm = "HS384"
        key = key * 2
    elif kind == "bad_subject":
        payload["sub"] = "not-an-id"
    elif kind == "wrong_audience":
        payload["aud"] = "another-service"
    elif kind == "wrong_issuer":
        payload["iss"] = "another-issuer"
    token = jwt.encode(payload, key, algorithm=algorithm)
    headers = {"Authorization": f"Bearer {token}"}
    if kind == "missing":
        headers = {}
    elif kind == "wrong_scheme":
        headers = {"Authorization": "Basic abc"}
    elif kind == "malformed":
        headers = {"Authorization": "Bearer not-a-token"}
    response = protected_client.get("/protected", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert token not in response.text


@pytest.mark.parametrize("key", [None, "too-short"])
def test_login_does_not_issue_tokens_without_secure_configuration(auth_api, monkeypatch, key):
    client, _ = auth_api
    if key is None:
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("JWT_SECRET_KEY", key)
    response = client.post("/api/auth/login", json={
        "email": "guest@example.com", "password": PASSWORD,
    })
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication is not configured."}
