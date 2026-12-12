"""Admin seat increments with PostgreSQL inventory locking."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.models import Booking, Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def seats_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        admin = User(email="admin@example.com", password_hash="unused", is_admin=True)
        event = Event(
            event_code="MORE-SEATS", name="Conference", venue="City Hall",
            category="conference", starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ticket_price="19.95", seats_available=5,
        )
        session.add_all([admin, event])
        session.flush()
        admin_id, event_id = admin.id, event.id
    token = create_access_token(admin_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, admin_id, event_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_add_seats_requires_authentication(seats_api, headers):
    client, sessions, _, _, event_id = seats_api
    response = client.post(f"/api/events/{event_id}/add-seats", headers=headers, json={"seats": 3})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5


def test_regular_user_cannot_add_seats(seats_api):
    client, sessions, headers, admin_id, event_id = seats_api
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = False
    response = client.post(f"/api/events/{event_id}/add-seats", headers=headers, json={"seats": 3})
    assert response.status_code == 403
    assert response.json() == {"detail": "Admin access required."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5


@pytest.mark.parametrize("initial", [0, 5, 2_147_483_646])
def test_admin_increments_seats_and_returns_updated_event(seats_api, initial):
    client, sessions, headers, _, event_id = seats_api
    with sessions.begin() as session:
        event = session.get(Event, event_id)
        event.seats_available = initial
        starts_at = event.starts_at
    response = client.post(f"/api/events/{event_id}/add-seats", headers=headers, json={"seats": 1})
    assert response.status_code == 200
    data = response.json()
    assert datetime.fromisoformat(data.pop("starts_at")) == starts_at
    assert data == {
        "id": event_id, "event_code": "MORE-SEATS", "name": "Conference",
        "venue": "City Hall", "category": "conference", "ticket_price": "19.95",
        "seats_available": initial + 1,
    }
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == initial + 1


@pytest.mark.parametrize("payload", [
    {}, {"seats": 0}, {"seats": -1}, {"seats": 1.5}, {"seats": True},
    {"seats": "3"}, {"seats": None}, {"seats": 2_147_483_648},
    {"seats": 1, "seats_available": 100},
])
def test_invalid_seat_request_changes_nothing(seats_api, payload):
    client, sessions, headers, _, event_id = seats_api
    response = client.post(f"/api/events/{event_id}/add-seats", headers=headers, json=payload)
    assert response.status_code == 422
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5


@pytest.mark.parametrize("target_id,status", [("invalid", 422), ("0", 422), ("-1", 422), ("999999", 404)])
def test_invalid_or_missing_event_cannot_receive_seats(seats_api, target_id, status):
    client, sessions, headers, _, event_id = seats_api
    response = client.post(f"/api/events/{target_id}/add-seats", headers=headers, json={"seats": 3})
    assert response.status_code == status
    if status == 404:
        assert response.json() == {"detail": "Event not found."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5


def test_resulting_inventory_cannot_exceed_integer_limit(seats_api):
    client, sessions, headers, _, event_id = seats_api
    response = client.post(f"/api/events/{event_id}/add-seats", headers=headers,
                           json={"seats": 2_147_483_647})
    assert response.status_code == 409
    assert response.json() == {"detail": "Available seats would exceed the supported limit."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5


def test_seats_can_be_added_to_past_event(seats_api):
    client, sessions, headers, _, event_id = seats_api
    with sessions.begin() as session:
        session.get(Event, event_id).starts_at = datetime.now(timezone.utc) - timedelta(days=1)
    response = client.post(f"/api/events/{event_id}/add-seats", headers=headers, json={"seats": 3})
    assert response.status_code == 200
    assert response.json()["seats_available"] == 8


def test_adding_seats_preserves_existing_bookings(seats_api):
    client, sessions, headers, _, event_id = seats_api
    booked = client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": 2})
    assert booked.status_code == 201
    response = client.post(f"/api/events/{event_id}/add-seats", headers=headers, json={"seats": 3})
    assert response.status_code == 200
    assert response.json()["seats_available"] == 6
    with sessions() as session:
        booking = session.get(Booking, booked.json()["id"])
        assert booking.tickets == 2
        assert str(booking.total_price) == "39.90"
        assert booking.status.value == "confirmed"


@pytest.mark.parametrize("initial,seats,statuses,expected", [
    (5, 3, [200, 200], 11), (2_147_483_646, 1, [200, 409], 2_147_483_647),
])
def test_concurrent_increments_preserve_inventory_and_limit(seats_api, initial, seats, statuses, expected):
    client, sessions, headers, _, event_id = seats_api
    with sessions.begin() as session:
        session.get(Event, event_id).seats_available = initial

    def add(_):
        return client.post(f"/api/events/{event_id}/add-seats", headers=headers,
                           json={"seats": seats}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        actual = list(pool.map(add, range(2)))
    assert sorted(actual) == statuses
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == expected


def test_concurrent_booking_and_increment_preserve_inventory(seats_api):
    client, sessions, headers, _, event_id = seats_api
    with ThreadPoolExecutor(max_workers=2) as pool:
        adding = pool.submit(client.post, f"/api/events/{event_id}/add-seats",
                             headers=headers, json={"seats": 3})
        booking = pool.submit(client.post, f"/api/events/{event_id}/book",
                              headers=headers, json={"tickets": 4})
        assert adding.result().status_code == 200
        assert booking.result().status_code == 201
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 4


def test_failed_commit_rolls_back_seat_increment(seats_api, monkeypatch):
    client, sessions, headers, _, event_id = seats_api

    def fail_commit(session):
        session.flush()
        raise RuntimeError("Simulated failure before commit")

    monkeypatch.setattr(Session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="Simulated failure"):
        client.post(f"/api/events/{event_id}/add-seats", headers=headers, json={"seats": 3})
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5
