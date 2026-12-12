"""Authenticated upcoming-event listing through HTTP."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def upcoming_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        user = User(email="guest@example.com", password_hash="unused")
        session.add(user)
        session.flush()
        user_id = user.id
    token = create_access_token(user_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, user_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_upcoming_events_require_authentication(auth_api, headers):
    client, _ = auth_api
    response = client.get("/api/events", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("is_admin", [False, True])
def test_lists_only_future_events_in_start_time_order(upcoming_api, is_admin):
    client, sessions, headers, user_id = upcoming_api
    now = datetime.now(timezone.utc)
    with sessions.begin() as session:
        session.get(User, user_id).is_admin = is_admin
        # Insert out of date order; sold-out events are still upcoming.
        for code, days, seats in [("LATER", 2, 10), ("PAST", -1, 10), ("NEXT", 1, 0)]:
            session.add(Event(
                event_code=code, name="Python Conference", venue="City Hall",
                category="conference", starts_at=now + timedelta(days=days),
                ticket_price="19.95", seats_available=seats,
            ))
        session.flush()
        next_id = session.scalar(select(Event.id).where(Event.event_code == "NEXT"))

    response = client.get("/api/events", headers=headers)

    assert response.status_code == 200
    events = response.json()
    assert [event["event_code"] for event in events] == ["NEXT", "LATER"]
    starts_at = events[0].pop("starts_at")
    assert datetime.fromisoformat(starts_at) == now + timedelta(days=1)
    assert events[0] == {
        "id": next_id, "event_code": "NEXT", "name": "Python Conference",
        "venue": "City Hall", "category": "conference",
        "ticket_price": "19.95", "seats_available": 0,
    }


@pytest.mark.parametrize("past_event", [False, True])
def test_no_upcoming_events_returns_empty_list(upcoming_api, past_event):
    client, sessions, headers, _ = upcoming_api
    if past_event:
        with sessions.begin() as session:
            session.add(Event(
                event_code="PAST", name="Past event", venue="City Hall",
                category="conference",
                starts_at=datetime.now(timezone.utc) - timedelta(days=1),
                ticket_price="0.00", seats_available=10,
            ))

    response = client.get("/api/events", headers=headers)

    assert response.status_code == 200
    assert response.json() == []
