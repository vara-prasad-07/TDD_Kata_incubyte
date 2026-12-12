"""Authenticated booking history is scoped to the current user."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import Booking, BookingStatus, Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def my_bookings_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        user = User(email="guest@example.com", password_hash="unused")
        other = User(email="other@example.com", password_hash="unused")
        event = Event(
            event_code="HISTORY", name="Past conference", venue="City Hall",
            category="conference", starts_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
            ticket_price="99.00", seats_available=100,
        )
        session.add_all([user, other, event])
        session.flush()
        user_id, other_id, event_id = user.id, other.id, event.id
    token = create_access_token(user_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, user_id, other_id, event_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_my_bookings_requires_authentication(auth_api, headers):
    client, _ = auth_api
    response = client.get("/api/bookings/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("is_admin", [False, True])
@pytest.mark.parametrize("spoof_user", [False, True])
def test_lists_only_own_history_newest_first(my_bookings_api, is_admin, spoof_user):
    client, sessions, headers, user_id, other_id, event_id = my_bookings_api
    now = datetime.now(timezone.utc)
    with sessions.begin() as session:
        session.get(User, user_id).is_admin = is_admin
        own = [
            Booking(user_id=user_id, event_id=event_id, tickets=1, total_price="19.95",
                    booked_at=now - timedelta(days=1), status=BookingStatus.CONFIRMED),
            Booking(user_id=user_id, event_id=event_id, tickets=2, total_price="39.90",
                    booked_at=now, status=BookingStatus.CONFIRMED),
            Booking(user_id=user_id, event_id=event_id, tickets=3, total_price="59.85",
                    booked_at=now, status=BookingStatus.CANCELLED),
        ]
        session.add_all(own)
        session.add(Booking(user_id=other_id, event_id=event_id, tickets=4,
                            total_price="79.80", booked_at=now + timedelta(seconds=1)))
        session.flush()
        expected_ids = [own[2].id, own[1].id, own[0].id]

    params = {"user_id": other_id} if spoof_user else {}
    response = client.get("/api/bookings/me", headers=headers, params=params)

    assert response.status_code == 200
    data = response.json()
    assert [booking["id"] for booking in data] == expected_ids
    assert all(booking["user_id"] == user_id for booking in data)
    assert [booking["status"] for booking in data] == ["cancelled", "confirmed", "confirmed"]
    assert datetime.fromisoformat(data[0].pop("booked_at")) == now
    assert data[0] == {
        "id": expected_ids[0], "user_id": user_id, "event_id": event_id,
        "tickets": 3, "total_price": "59.85", "status": "cancelled",
    }
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 100
        assert len(list(session.scalars(select(Booking)))) == 4
        assert session.get(Booking, expected_ids[0]).status == BookingStatus.CANCELLED


@pytest.mark.parametrize("is_admin", [False, True])
def test_returns_empty_list_when_only_others_have_bookings(my_bookings_api, is_admin):
    client, sessions, headers, user_id, other_id, event_id = my_bookings_api
    with sessions.begin() as session:
        session.get(User, user_id).is_admin = is_admin
        session.add(Booking(user_id=other_id, event_id=event_id, tickets=1, total_price="19.95"))
    response = client.get("/api/bookings/me", headers=headers)
    assert response.status_code == 200
    assert response.json() == []


def test_deleted_user_token_cannot_read_bookings(my_bookings_api):
    client, sessions, headers, user_id, _, _ = my_bookings_api
    with sessions.begin() as session:
        session.delete(session.get(User, user_id))
    response = client.get("/api/bookings/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
