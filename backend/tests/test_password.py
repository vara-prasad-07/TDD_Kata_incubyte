"""Authenticated password changes through HTTP and PostgreSQL."""

import pytest

from app.models import User


@pytest.fixture
def account(auth_api):
    client, sessions = auth_api
    credentials = {"email": "member@example.com", "password": "original-secret"}
    user_id = client.post("/api/auth/register", json=credentials).json()["id"]
    assert client.post("/api/auth/verify-email", json={
        "email": credentials["email"], "code": client.outbox[-1][2],
    }).status_code == 200
    token = client.post("/api/auth/login", json=credentials).json()["access_token"]
    return client, sessions, user_id, credentials, {"Authorization": "Bearer " + token}


path = "/api/auth/password"
change = {
    "current_password": "original-secret",
    "new_password": "replacement-secret",
    "confirm_password": "replacement-secret",
}


@pytest.mark.parametrize("admin", [False, True])
def test_password_change_rotates_sessions(account, admin):
    client, sessions, user_id, credentials, headers = account
    with sessions.begin() as db:
        db.get(User, user_id).is_admin = admin
    current = {"current_password": credentials["password"]}
    assert (
        client.post(path + "/verify", headers=headers, json=current).status_code == 204
    )
    result = client.put(path, headers=headers, json=change)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    new_headers = {"Authorization": "Bearer " + result.json()["access_token"]}
    assert client.get("/api/auth/me", headers=new_headers).json()["is_admin"] == admin
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert client.post("/api/auth/login", json=credentials).status_code == 401
    credentials["password"] = change["new_password"]
    login = client.post("/api/auth/login", json=credentials)
    fresh = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert client.get("/api/auth/me", headers=fresh).status_code == 200


def test_password_change_protects_account(account):
    client, _, _, credentials, headers = account
    assert client.put(path, json=change).status_code == 401
    wrong = {"current_password": "incorrect-secret"}
    assert client.post(path + "/verify", json=wrong).status_code == 401
    assert client.post(path + "/verify", headers=headers, json=wrong).status_code == 400
    for fields, status in [
        (wrong, 400),
        ({"confirm_password": "different"}, 422),
        ({"new_password": "tiny", "confirm_password": "tiny"}, 422),
        (
            {"new_password": "original-secret", "confirm_password": "original-secret"},
            422,
        ),
        ({"user_id": 7}, 422),
    ]:
        response = client.put(path, headers=headers, json=change | fields)
        assert response.status_code == status
        assert "secret" not in response.text
    assert client.post("/api/auth/login", json=credentials).status_code == 200
