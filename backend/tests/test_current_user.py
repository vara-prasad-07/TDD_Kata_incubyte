"""Account details use the authenticated user's current database values."""

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.models import User
from app.security import create_access_token, decode_access_token, get_jwt_settings


@pytest.fixture
def account_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        user = User(email="guest@example.com", password_hash="private-hash")
        session.add(user)
        session.flush()
        user_id = user.id
    token = create_access_token(user_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, user_id


@pytest.mark.parametrize("is_admin", [False, True])
def test_returns_only_current_user_id_email_and_role(account_api, is_admin):
    client, sessions, headers, user_id = account_api
    with sessions.begin() as session:
        session.get(User, user_id).is_admin = is_admin

    response = client.get("/api/auth/me", headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "id": user_id, "email": "guest@example.com", "is_admin": is_admin,
    }
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"


def test_same_token_reflects_promotion_demotion_and_email_changes(account_api):
    client, sessions, headers, user_id = account_api
    initial = client.get("/api/auth/me", headers=headers)
    assert initial.status_code == 200
    assert initial.json()["is_admin"] is False
    for role, email in [(True, "admin@example.com"), (False, "member@example.com")]:
        with sessions.begin() as session:
            user = session.get(User, user_id)
            user.is_admin = role
            user.email = email
        response = client.get("/api/auth/me", headers=headers)
        assert response.status_code == 200
        assert response.json() == {"id": user_id, "email": email, "is_admin": role}


def test_query_parameters_cannot_select_other_user_or_role(account_api):
    client, sessions, headers, user_id = account_api
    with sessions.begin() as session:
        other = User(email="other@example.com", password_hash="other-private-hash", is_admin=True)
        session.add(other)
        session.flush()
        other_id = other.id
    response = client.get(
        "/api/auth/me", headers=headers, params={"user_id": other_id, "is_admin": "true"},
    )
    assert response.status_code == 200
    assert response.json() == {"id": user_id, "email": "guest@example.com", "is_admin": False}


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_current_user_requires_authentication(auth_api, headers):
    client, _ = auth_api
    response = client.get("/api/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired authentication token."}
    assert response.headers["www-authenticate"] == "Bearer"


def test_expired_token_cannot_fetch_account(account_api):
    client, _, headers, _ = account_api
    settings = get_jwt_settings()
    payload = decode_access_token(headers["Authorization"].split()[1], settings)
    payload["iat"] = datetime.now(timezone.utc) - timedelta(hours=2)
    payload["exp"] = datetime.now(timezone.utc) - timedelta(hours=1)
    token = jwt.encode(payload, settings.secret_key, algorithm="HS256")
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_deleted_user_token_cannot_fetch_account(account_api):
    client, sessions, headers, user_id = account_api
    with sessions.begin() as session:
        session.delete(session.get(User, user_id))
    response = client.get("/api/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("key", [None, "too-short"])
def test_current_user_requires_secure_jwt_configuration(account_api, monkeypatch, key):
    client, _, headers, _ = account_api
    if key is None:
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("JWT_SECRET_KEY", key)
    response = client.get("/api/auth/me", headers=headers)
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication is not configured."}


def test_registered_user_can_login_and_fetch_account(auth_api):
    client, _ = auth_api
    credentials = {"email": "  GUEST@Example.COM  ", "password": "a long enough password"}
    registration = client.post("/api/auth/register", json=credentials)
    assert registration.status_code == 201
    assert client.post("/api/auth/verify-email", json={
        "email": credentials["email"], "code": client.outbox[-1][2],
    }).status_code == 200
    login = client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200
    response = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "id": registration.json()["id"], "email": "guest@example.com", "is_admin": False,
    }
