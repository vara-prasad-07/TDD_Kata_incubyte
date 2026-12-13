"""Owner-only cancellation restores inventory exactly once."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models import Booking, BookingStatus, Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def cancel_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        owner = User(email="owner@example.com", password_hash="unused")
        event = Event(
            event_code="CANCEL-ME", name="Conference", venue="City Hall", category="conference",
            starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ticket_price="25.00", seats_available=3,
        )
        session.add_all([owner, event])
        session.flush()
        booking = Booking(user_id=owner.id, event_id=event.id, tickets=2, total_price="39.90")
        session.add(booking)
        session.flush()
        owner_id, event_id, booking_id = owner.id, event.id, booking.id
    token = create_access_token(owner_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, owner_id, event_id, booking_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_cancellation_requires_authentication(cancel_api, headers):
    client, sessions, _, _, event_id, booking_id = cancel_api
    response = client.post(f"/api/bookings/{booking_id}/cancel", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 3
        assert session.get(Booking, booking_id).status == BookingStatus.CONFIRMED


@pytest.mark.parametrize("is_admin", [False, True])
def test_owner_cancels_and_preserves_booking_history(cancel_api, is_admin):
    client, sessions, headers, owner_id, event_id, booking_id = cancel_api
    with sessions.begin() as session:
        session.get(User, owner_id).is_admin = is_admin
        booked_at = session.get(Booking, booking_id).booked_at
    response = client.post(f"/api/bookings/{booking_id}/cancel", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert datetime.fromisoformat(data.pop("booked_at")) == booked_at
    assert data == {
        "id": booking_id, "user_id": owner_id, "event_id": event_id,
        "tickets": 2, "total_price": "39.90", "status": "cancelled",
    }
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5
        booking = session.get(Booking, booking_id)
        assert booking.status == BookingStatus.CANCELLED
        assert booking.total_price == Decimal("39.90")
        assert booking.booked_at == booked_at
    history = client.get("/api/bookings/me", headers=headers)
    assert history.status_code == 200
    assert history.json()[0]["status"] == "cancelled"


@pytest.mark.parametrize("is_admin", [False, True])
def test_other_user_cannot_cancel_even_if_admin(cancel_api, is_admin):
    client, sessions, _, _, event_id, booking_id = cancel_api
    with sessions.begin() as session:
        other = User(email="other@example.com", password_hash="unused", is_admin=is_admin)
        session.add(other)
        session.flush()
        token = create_access_token(other.id, get_jwt_settings())
    response = client.post(f"/api/bookings/{booking_id}/cancel",
                           headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert response.json() == {"detail": "Only the booking owner can cancel."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 3
        assert session.get(Booking, booking_id).status == BookingStatus.CONFIRMED


@pytest.mark.parametrize("target_id,status", [("invalid", 422), ("0", 422), ("-1", 422), ("999999", 404)])
def test_invalid_or_missing_booking_cannot_be_cancelled(cancel_api, target_id, status):
    client, sessions, headers, _, event_id, _ = cancel_api
    response = client.post(f"/api/bookings/{target_id}/cancel", headers=headers)
    assert response.status_code == status
    if status == 404:
        assert response.json() == {"detail": "Booking not found."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 3


def test_booking_cannot_be_cancelled_twice(cancel_api):
    client, sessions, headers, _, event_id, booking_id = cancel_api
    assert client.post(f"/api/bookings/{booking_id}/cancel", headers=headers).status_code == 200
    response = client.post(f"/api/bookings/{booking_id}/cancel", headers=headers)
    assert response.status_code == 409
    assert response.json() == {"detail": "Booking is already cancelled."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5


@pytest.mark.parametrize("days", [-1, 0])
def test_started_event_prevents_cancellation(cancel_api, days):
    client, sessions, headers, _, event_id, booking_id = cancel_api
    with sessions.begin() as session:
        session.get(Event, event_id).starts_at = datetime.now(timezone.utc) + timedelta(days=days)
    response = client.post(f"/api/bookings/{booking_id}/cancel", headers=headers)
    assert response.status_code == 409
    assert response.json() == {"detail": "Event has already started."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 3
        assert session.get(Booking, booking_id).status == BookingStatus.CONFIRMED


def test_restored_inventory_cannot_overflow(cancel_api):
    client, sessions, headers, _, event_id, booking_id = cancel_api
    with sessions.begin() as session:
        session.get(Event, event_id).seats_available = 2_147_483_647
    response = client.post(f"/api/bookings/{booking_id}/cancel", headers=headers)
    assert response.status_code == 409
    assert response.json() == {"detail": "Restored seats would exceed the supported limit."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 2_147_483_647
        assert session.get(Booking, booking_id).status == BookingStatus.CONFIRMED


def test_failure_after_flush_rolls_back_cancellation_and_seats(cancel_api, monkeypatch):
    client, sessions, headers, _, event_id, booking_id = cancel_api

    def fail_commit(session):
        session.flush()
        raise RuntimeError("Simulated failure before commit")

    monkeypatch.setattr(Session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="Simulated failure"):
        client.post(f"/api/bookings/{booking_id}/cancel", headers=headers)
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 3
        assert session.get(Booking, booking_id).status == BookingStatus.CONFIRMED


def test_concurrent_cancellation_restores_tickets_once(cancel_api):
    client, sessions, headers, _, event_id, booking_id = cancel_api

    def cancel(_):
        return client.post(f"/api/bookings/{booking_id}/cancel", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(cancel, range(2)))
    assert sorted(statuses) == [200, 409]
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5
        assert session.get(Booking, booking_id).status == BookingStatus.CANCELLED


def test_concurrent_cancellations_for_same_event_preserve_both_returns(cancel_api):
    client, sessions, headers, owner_id, event_id, booking_id = cancel_api
    with sessions.begin() as session:
        other = Booking(user_id=owner_id, event_id=event_id, tickets=1, total_price="25.00")
        session.add(other)
        session.flush()
        other_id = other.id

    def cancel(target):
        return client.post(f"/api/bookings/{target}/cancel", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(cancel, [booking_id, other_id])) == [200, 200]
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 6
        assert session.get(Booking, other_id).status == BookingStatus.CANCELLED


@pytest.mark.parametrize("path,payload,expected,status", [
    ("/api/events/{id}/book", {"tickets": 1}, 4, 201),
    ("/api/events/{id}/add-seats", {"seats": 3}, 8, 200),
])
def test_cancellation_coordinates_with_inventory_writes(cancel_api, path, payload, expected, status):
    client, sessions, headers, owner_id, event_id, booking_id = cancel_api
    with sessions.begin() as session:
        session.get(User, owner_id).is_admin = True
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        cancelling = pool.submit(client.post, f"/api/bookings/{booking_id}/cancel", headers=headers)
        writing = pool.submit(client.post, path.format(id=event_id), headers=headers, json=payload)
        assert cancelling.result().status_code == 200
        assert writing.result().status_code == status
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == expected
