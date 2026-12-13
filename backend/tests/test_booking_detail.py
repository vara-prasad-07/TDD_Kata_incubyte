"""Booking confirmations include event details and require current ownership."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.models import Booking, BookingStatus, Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def confirmation_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        owner = User(email="owner@example.com", password_hash="unused")
        other = User(email="other@example.com", password_hash="unused")
        event = Event(
            event_code="CONFIRM", name="Conference", venue="City Hall",
            category="conference", starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ticket_price="25.00", seats_available=0,
        )
        session.add_all([owner, other, event])
        session.flush()
        booking = Booking(user_id=owner.id, event_id=event.id, tickets=2, total_price="39.90")
        session.add(booking)
        session.flush()
        ids = owner.id, other.id, event.id, booking.id
    token = create_access_token(owner.id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, *ids


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_confirmation_requires_authentication(confirmation_api, headers):
    client, _, _, _, _, _, booking_id = confirmation_api
    response = client.get(f"/api/bookings/{booking_id}", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("is_admin", [False, True])
@pytest.mark.parametrize("days", [-1, 1])
@pytest.mark.parametrize("booking_status", [BookingStatus.CONFIRMED, BookingStatus.CANCELLED])
def test_owner_fetches_booking_with_current_event_details(
    confirmation_api, is_admin, days, booking_status,
):
    client, sessions, headers, owner_id, _, event_id, booking_id = confirmation_api
    starts_at = datetime.now(timezone.utc) + timedelta(days=days)
    with sessions.begin() as session:
        session.get(User, owner_id).is_admin = is_admin
        event = session.get(Event, event_id)
        event.starts_at = starts_at
        event.name = "Updated conference"
        booking = session.get(Booking, booking_id)
        booking.status = booking_status
        booked_at = booking.booked_at

    response = client.get(f"/api/bookings/{booking_id}", headers=headers)

    assert response.status_code == 200
    data = response.json()
    assert datetime.fromisoformat(data.pop("booked_at")) == booked_at
    event_data = data.pop("event")
    assert data == {
        "id": booking_id, "user_id": owner_id, "event_id": event_id,
        "tickets": 2, "total_price": "39.90", "status": booking_status.value,
    }
    assert datetime.fromisoformat(event_data.pop("starts_at")) == starts_at
    assert event_data == {
        "id": event_id, "event_code": "CONFIRM", "name": "Updated conference",
        "venue": "City Hall", "category": "conference",
        "ticket_price": "25.00", "seats_available": 0,
    }
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 0
        saved = session.get(Booking, booking_id)
        assert saved.status == booking_status
        assert saved.total_price == Decimal("39.90")
        assert saved.booked_at == booked_at


@pytest.mark.parametrize("is_admin", [False, True])
def test_other_user_cannot_fetch_confirmation_even_if_admin(confirmation_api, is_admin):
    client, sessions, _, owner_id, other_id, _, booking_id = confirmation_api
    with sessions.begin() as session:
        session.get(User, other_id).is_admin = is_admin
    token = create_access_token(other_id, get_jwt_settings())

    response = client.get(
        f"/api/bookings/{booking_id}", headers={"Authorization": f"Bearer {token}"},
        params={"user_id": owner_id},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Only the booking owner can view this booking."}


def test_ownership_is_checked_again_on_every_request(confirmation_api):
    client, sessions, headers, _, other_id, _, booking_id = confirmation_api
    assert client.get(f"/api/bookings/{booking_id}", headers=headers).status_code == 200
    with sessions.begin() as session:
        session.get(Booking, booking_id).user_id = other_id

    denied = client.get(f"/api/bookings/{booking_id}", headers=headers)

    assert denied.status_code == 403
    assert denied.json() == {"detail": "Only the booking owner can view this booking."}
    token = create_access_token(other_id, get_jwt_settings())
    assert client.get(
        f"/api/bookings/{booking_id}", headers={"Authorization": f"Bearer {token}"},
    ).status_code == 200


@pytest.mark.parametrize("target_id,status", [
    ("invalid", 422), ("0", 422), ("-1", 422), ("999999", 404),
])
def test_invalid_or_missing_confirmation(confirmation_api, target_id, status):
    client, _, headers, _, _, _, _ = confirmation_api
    response = client.get(f"/api/bookings/{target_id}", headers=headers)
    assert response.status_code == status
    if status == 404:
        assert response.json() == {"detail": "Booking not found."}


def test_deleted_user_token_cannot_fetch_confirmation(confirmation_api):
    client, sessions, _, _, other_id, _, booking_id = confirmation_api
    token = create_access_token(other_id, get_jwt_settings())
    with sessions.begin() as session:
        session.delete(session.get(User, other_id))
    response = client.get(
        f"/api/bookings/{booking_id}", headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
