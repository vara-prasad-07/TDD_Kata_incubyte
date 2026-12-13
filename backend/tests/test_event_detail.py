"""Authenticated event detail lookup through HTTP."""

from datetime import datetime, timedelta, timezone

import pytest

from app.models import Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def detail_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        user = User(email="reader@example.com", password_hash="unused")
        session.add(user)
        session.flush()
        user_id = user.id
    token = create_access_token(user_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, user_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_event_detail_requires_authentication(auth_api, headers):
    client, _ = auth_api
    response = client.get("/api/events/999999", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_deleted_user_cannot_fetch_event(detail_api):
    client, sessions, headers, user_id = detail_api
    with sessions.begin() as session:
        session.delete(session.get(User, user_id))

    response = client.get("/api/events/999999", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("is_admin", [False, True])
@pytest.mark.parametrize("days", [-1, 1])
@pytest.mark.parametrize("seats", [0, 10])
def test_fetches_exact_event_including_past_and_sold_out(detail_api, is_admin, days, seats):
    client, sessions, headers, user_id = detail_api
    starts_at = datetime.now(timezone.utc) + timedelta(days=days)
    with sessions.begin() as session:
        session.get(User, user_id).is_admin = is_admin
        session.add(Event(
            event_code="OTHER", name="Other event", venue="Other venue",
            category="music", starts_at=starts_at,
            ticket_price="0.00", seats_available=20,
        ))
        event = Event(
            event_code="DETAIL", name="Python Conference", venue="City Hall",
            category="conference", starts_at=starts_at,
            ticket_price="19.95", seats_available=seats,
        )
        session.add(event)
        session.flush()
        event_id = event.id

    response = client.get(f"/api/events/{event_id}", headers=headers)

    assert response.status_code == 200
    details = response.json()
    assert len(details.pop("revision")) == 64
    assert datetime.fromisoformat(details.pop("starts_at")) == starts_at
    assert details == {
        "id": event_id, "event_code": "DETAIL", "name": "Python Conference",
        "venue": "City Hall", "category": "conference",
        "ticket_price": "19.95", "seats_available": seats,
    }
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == seats


def test_missing_event_returns_404(detail_api):
    client, _, headers, _ = detail_api

    response = client.get("/api/events/999999", headers=headers)

    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found."}


@pytest.mark.parametrize("event_id", ["invalid", "0", "-1"])
def test_invalid_detail_id_returns_422(detail_api, event_id):
    client, _, headers, _ = detail_api
    assert client.get(f"/api/events/{event_id}", headers=headers).status_code == 422
