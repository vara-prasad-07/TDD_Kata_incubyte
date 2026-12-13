"""Authenticated bookings, price history, and atomic seat inventory."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Booking, BookingStatus, Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def booking_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        user = User(email="guest@example.com", password_hash="unused")
        event = Event(
            event_code="BOOK-ME", name="Conference", venue="City Hall", category="conference",
            starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ticket_price=Decimal("19.95"), seats_available=5,
        )
        session.add_all([user, event])
        session.flush()
        user_id, event_id = user.id, event.id
    token = create_access_token(user_id, get_jwt_settings())
    headers = {"Authorization": f"Bearer {token}"}
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    return client, sessions, headers, user_id, event_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_booking_requires_authentication(booking_api, headers):
    client, sessions, _, _, event_id = booking_api
    response = client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": 2})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5
        assert session.scalar(select(Booking)) is None


@pytest.mark.parametrize("is_admin", [False, True])
def test_authenticated_user_books_and_preserves_price_history(booking_api, is_admin):
    client, sessions, headers, user_id, event_id = booking_api
    with sessions.begin() as session:
        session.get(User, user_id).is_admin = is_admin
    before = datetime.now(timezone.utc)
    response = client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": 2})
    assert response.status_code == 201
    data = response.json()
    assert set(data) == {"id", "user_id", "event_id", "tickets", "total_price", "booked_at", "status"}
    assert data["user_id"] == user_id
    assert data["event_id"] == event_id
    assert data["tickets"] == 2
    assert data["total_price"] == "39.90"
    assert data["status"] == "confirmed"
    assert before <= datetime.fromisoformat(data["booked_at"]) <= datetime.now(timezone.utc)
    with sessions.begin() as session:
        booking = session.get(Booking, data["id"])
        assert (booking.user_id, booking.event_id, booking.tickets) == (user_id, event_id, 2)
        assert booking.total_price == Decimal("39.90")
        assert booking.status == BookingStatus.CONFIRMED
        event = session.get(Event, event_id)
        assert event.seats_available == 3
        event.ticket_price = Decimal("25.00")
    with sessions() as session:
        assert session.get(Booking, data["id"]).total_price == Decimal("39.90")


@pytest.mark.parametrize("price,seats,total", [
    ("0.00", 5, "0.00"),
    ("9999999999.99", 2_147_483_647, "21474836469978525163.53"),
])
def test_can_book_all_available_seats_including_free_and_large_totals(booking_api, price, seats, total):
    client, sessions, headers, _, event_id = booking_api
    with sessions.begin() as session:
        event = session.get(Event, event_id)
        event.ticket_price = Decimal(price)
        event.seats_available = seats
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    response = client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": seats})
    assert response.status_code == 201
    assert response.json()["total_price"] == total
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 0
        assert session.get(Booking, response.json()["id"]).total_price == Decimal(total)


@pytest.mark.parametrize("payload", [
    {}, {"tickets": 0}, {"tickets": -1}, {"tickets": 1.5}, {"tickets": True},
    {"tickets": "2"}, {"tickets": None}, {"tickets": 2_147_483_648},
    {"tickets": 1, "user_id": 99}, {"tickets": 1, "total_price": "0.00"},
])
def test_invalid_booking_changes_nothing(booking_api, payload):
    client, sessions, headers, _, event_id = booking_api
    response = client.post(f"/api/events/{event_id}/book", headers=headers, json=payload)
    assert response.status_code == 422
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5
        assert session.scalar(select(Booking)) is None


@pytest.mark.parametrize("seats", [0, 1])
def test_insufficient_seats_rejects_booking_without_changes(booking_api, seats):
    client, sessions, headers, _, event_id = booking_api
    with sessions.begin() as session:
        session.get(Event, event_id).seats_available = seats
    response = client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": 2})
    assert response.status_code == 409
    assert response.json() == {"detail": "Not enough seats available."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == seats
        assert session.scalar(select(Booking)) is None


def test_started_event_cannot_be_booked(booking_api):
    client, sessions, headers, _, event_id = booking_api
    with sessions.begin() as session:
        session.get(Event, event_id).starts_at = datetime.now(timezone.utc)
    response = client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": 1})
    assert response.status_code == 409
    assert response.json() == {"detail": "Event has already started."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5
        assert session.scalar(select(Booking)) is None


@pytest.mark.parametrize("target_id,status", [("invalid", 422), ("0", 422), ("-1", 422), ("999999", 404)])
def test_invalid_or_missing_event_cannot_be_booked(booking_api, target_id, status):
    client, sessions, headers, _, _ = booking_api
    response = client.post(f"/api/events/{target_id}/book", headers=headers, json={"tickets": 1})
    assert response.status_code == status
    if status == 404:
        assert response.json() == {"detail": "Event not found."}
    with sessions() as session:
        assert session.scalar(select(Booking)) is None


def test_failure_after_flush_rolls_back_booking_and_seats(booking_api, monkeypatch):
    client, sessions, headers, _, event_id = booking_api

    def fail_commit(session):
        session.flush()
        raise RuntimeError("Simulated failure before commit")

    monkeypatch.setattr(Session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="Simulated failure"):
        client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": 2})
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5
        assert session.scalar(select(Booking)) is None


@pytest.mark.parametrize("tickets,statuses,remaining,count", [
    (4, [201, 409], 1, 1), (2, [201, 201], 1, 2),
])
def test_concurrent_bookings_use_current_seat_inventory(booking_api, tickets, statuses, remaining, count):
    client, sessions, headers, _, event_id = booking_api

    def book(_):
        return client.post(f"/api/events/{event_id}/book", headers=headers,
                           json={"tickets": tickets}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        actual = list(pool.map(book, range(2)))
    assert sorted(actual) == statuses
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == remaining
        bookings = list(session.scalars(select(Booking)))
        assert len(bookings) == count
        assert sum(booking.tickets for booking in bookings) == 5 - remaining
