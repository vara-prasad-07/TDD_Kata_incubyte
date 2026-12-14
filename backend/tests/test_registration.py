"""Exercise public registration through HTTP and real PostgreSQL transactions."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from pwdlib import PasswordHash
from sqlalchemy import func, select

from app.models import User


PASSWORD = "a sufficiently long password"


def test_public_registration_persists_hashed_password_and_safe_response(auth_api):
    client, sessions = auth_api
    response = client.post("/api/auth/register", json={
        "email": "  Guest@Example.COM  ", "password": PASSWORD,
    })
    assert response.status_code == 201
    data = response.json()
    assert set(data) == {"id", "email", "is_admin", "created_at", "verification_required"}
    assert data["verification_required"] is True
    assert data["email"] == "guest@example.com"
    assert data["is_admin"] is False
    assert data["created_at"]
    assert PASSWORD not in response.text
    with sessions() as session:
        user = session.get(User, data["id"])
        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash != PASSWORD
        assert PasswordHash.recommended().verify(PASSWORD, user.password_hash)


def test_duplicate_email_is_case_insensitive_and_does_not_break_later_requests(auth_api):
    client, sessions = auth_api
    assert client.post("/api/auth/register", json={
        "email": "guest@example.com", "password": PASSWORD,
    }).status_code == 201
    duplicate = client.post("/api/auth/register", json={
        "email": "GUEST@EXAMPLE.COM", "password": "another sufficiently long password",
    })
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Email already registered."}
    assert "INSERT" not in duplicate.text
    assert client.post("/api/auth/register", json={
        "email": "other@example.com", "password": PASSWORD,
    }).status_code == 201
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 2
        user = session.scalar(select(User).where(User.email == "guest@example.com"))
        assert PasswordHash.recommended().verify(PASSWORD, user.password_hash)


@pytest.mark.parametrize("payload", [
    {}, {"email": "guest@example.com"}, {"password": PASSWORD},
    {"email": "invalid", "password": PASSWORD},
    {"email": None, "password": PASSWORD},
    {"email": "guest@example.com", "password": "short"},
    {"email": "guest@example.com", "password": "x" * 129},
    {"email": "guest@example.com", "password": None},
    {"email": "guest@example.com", "password": 123456789012345},
    {"email": "guest@example.com", "password": PASSWORD, "is_admin": True},
    {"email": "guest@example.com", "password": PASSWORD, "password_hash": "injected"},
    {"email": "guest@example.com", "password": PASSWORD, "id": 1},
])
def test_invalid_registration_does_not_store_user_or_echo_secrets(auth_api, payload):
    client, sessions = auth_api
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 422
    assert PASSWORD not in response.text
    assert all("input" not in error and "ctx" not in error
               for error in response.json()["detail"])
    assert "injected" not in response.text
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0


def test_malformed_json_does_not_echo_request_body(auth_api):
    client, _ = auth_api
    response = client.post("/api/auth/register", content='{"password":"secret",',
                           headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert "secret" not in response.text


def test_password_is_not_trimmed_and_hashes_are_salted(auth_api):
    client, sessions = auth_api
    password = "  a long password with spaces  "
    for email in ("first@example.com", "second@example.com"):
        assert client.post("/api/auth/register", json={
            "email": email, "password": password,
        }).status_code == 201
    with sessions() as session:
        users = session.scalars(select(User)).all()
        assert users[0].password_hash != users[1].password_hash
        hasher = PasswordHash.recommended()
        assert all(hasher.verify(password, user.password_hash) for user in users)
        assert not hasher.verify(password.strip(), users[0].password_hash)


@pytest.mark.parametrize("password", ["x" * 6, "x" * 128, "界" * 6])
def test_password_boundaries_and_unicode_are_supported(auth_api, password):
    client, sessions = auth_api
    assert client.post("/api/auth/register", json={
        "email": "guest@example.com", "password": password,
    }).status_code == 201
    with sessions() as session:
        user = session.scalar(select(User))
        assert PasswordHash.recommended().verify(password, user.password_hash)


def test_concurrent_duplicate_registration_creates_exactly_one_account(auth_api):
    client, sessions = auth_api

    def register(email):
        return client.post("/api/auth/register", json={
            "email": email, "password": PASSWORD,
        }).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(register, ["guest@example.com", "GUEST@EXAMPLE.COM"]))
    assert sorted(statuses) == [201, 409]
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1
