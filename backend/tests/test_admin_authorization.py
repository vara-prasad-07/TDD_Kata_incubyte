"""Admin authorization uses the authenticated user's current database role."""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_admin
from app.models import User
from app.security import create_access_token, get_jwt_settings
from main import app


@pytest.fixture
def admin_access(auth_api):
    _, sessions = auth_api
    with sessions.begin() as session:
        user = User(email="admin@example.com", password_hash="unused", is_admin=True)
        session.add(user)
        session.flush()
        user_id = user.id

    protected = FastAPI()
    protected.dependency_overrides.update(app.dependency_overrides)

    @protected.get("/admin-only")
    def admin_only(user=Depends(get_current_admin)):
        return {"id": user.id}

    token = create_access_token(user_id, get_jwt_settings())
    with TestClient(protected) as client:
        yield client, sessions, user_id, {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_admin_access_requires_valid_authentication(admin_access, headers):
    client, _, _, _ = admin_access
    response = client.get("/admin-only", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_admin_access_uses_current_role_without_reissuing_token(admin_access):
    client, sessions, user_id, headers = admin_access
    assert client.get("/admin-only", headers=headers).json() == {"id": user_id}

    with sessions.begin() as session:
        session.get(User, user_id).is_admin = False
    response = client.get("/admin-only", headers=headers)
    assert response.status_code == 403
    assert response.json() == {"detail": "Admin access required."}

    with sessions.begin() as session:
        session.get(User, user_id).is_admin = True
    assert client.get("/admin-only", headers=headers).status_code == 200
