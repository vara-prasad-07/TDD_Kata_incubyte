"""Admin seat increments with PostgreSQL inventory locking."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.models import Booking, Event, User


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
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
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
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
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


def test_addition_reserves_capacity_for_every_confirmed_ticket(seats_api):
    client, sessions, headers, _, event_id = seats_api
    path = f"/api/events/{event_id}"
    revision = client.get(path, headers=headers).json()["revision"]
    bookings = []
    for tickets in (2, 2, 1):
        result = client.post(
            path + "/book",
            headers={**headers, "Event-Revision": revision},
            json={"tickets": tickets},
        )
        assert result.status_code == 201
        bookings.append(result.json()["id"])

    def cancel(booking_id):
        return client.post(f"/api/bookings/{booking_id}/cancel", headers=headers)

    assert cancel(bookings.pop()).status_code == 200
    # One available seat and four confirmed tickets still occupy five places.
    keyed = {**headers, "Idempotency-Key": "capacity"}
    rejected = client.post(
        path + "/add-seats", headers=keyed, json={"seats": 2_147_483_643}
    )
    assert rejected.status_code == 409
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 1

    # A rejected addition must leave the key free and cancelled tickets must
    # not count twice. Fill exactly to capacity, then restore both bookings.
    accepted = client.post(
        path + "/add-seats", headers=keyed, json={"seats": 2_147_483_642}
    )
    assert accepted.status_code == 200
    for booking_id in bookings:
        assert cancel(booking_id).status_code == 200
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 2_147_483_647


def test_concurrent_additions_cannot_use_reserved_cancellation_capacity(seats_api):
    client, sessions, headers, _, event_id = seats_api
    path = f"/api/events/{event_id}"
    with sessions.begin() as session:
        session.get(Event, event_id).seats_available = 2_147_483_646
    revision = client.get(path, headers=headers).json()["revision"]
    booked = client.post(
        path + "/book",
        headers={**headers, "Event-Revision": revision},
        json={"tickets": 2},
    )
    assert booked.status_code == 201

    def add(_):
        return client.post(
            path + "/add-seats", headers=headers, json={"seats": 1}
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(add, range(2))) == [200, 409]
    cancelled = client.post(
        f"/api/bookings/{booked.json()['id']}/cancel", headers=headers
    )
    assert cancelled.status_code == 200
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 2_147_483_647
