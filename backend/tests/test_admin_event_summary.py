"""Admin event summaries report booking value without implying payment collection."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from app.models import Booking, BookingStatus, Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def summary_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        admin = User(email="admin@example.com", password_hash="private-hash", is_admin=True)
        customer = User(email="customer@example.com", password_hash="private-hash")
        events = [Event(
            event_code=code, name="Conference", venue="City Hall", category="conference",
            starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ticket_price="99.00", seats_available=13,
        ) for code in ["SUMMARY", "OTHER"]]
        session.add_all([admin, customer, *events])
        session.flush()
        for event, tickets, value, booking_status in [
            (events[0], 2, "19.95", BookingStatus.CONFIRMED),
            (events[0], 5, "0.10", BookingStatus.CONFIRMED),
            (events[0], 4, "100.00", BookingStatus.CANCELLED),
            (events[1], 99, "999.00", BookingStatus.CONFIRMED),
            (events[1], 88, "888.00", BookingStatus.CANCELLED),
        ]:
            session.add(Booking(user_id=customer.id, event_id=event.id, tickets=tickets,
                                total_price=value, status=booking_status))
        admin_id, customer_id, event_id = admin.id, customer.id, events[0].id
    token = create_access_token(admin_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, admin_id, customer_id, event_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_summary_requires_authentication(summary_api, headers):
    client, _, _, _, _, event_id = summary_api
    response = client.get(f"/api/admin/events/{event_id}/summary", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_regular_user_cannot_read_summary_even_with_bookings(summary_api):
    client, _, _, _, customer_id, event_id = summary_api
    token = create_access_token(customer_id, get_jwt_settings())
    response = client.get(f"/api/admin/events/{event_id}/summary",
                          headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert response.json() == {"detail": "Admin access required."}


def test_summary_checks_current_admin_role_with_same_token(summary_api):
    client, sessions, headers, admin_id, _, event_id = summary_api
    path = f"/api/admin/events/{event_id}/summary"
    assert client.get(path, headers=headers).status_code == 200
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = False
    for target in [path, "/api/admin/events/999999/summary"]:
        response = client.get(target, headers=headers)
        assert response.status_code == 403
        assert response.json() == {"detail": "Admin access required."}
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = True
    assert client.get(path, headers=headers).status_code == 200


@pytest.mark.parametrize("days", [-1, 1])
@pytest.mark.parametrize("seats", [0, 13])
def test_summary_uses_ticket_quantities_stored_totals_and_current_seats(summary_api, days, seats):
    client, sessions, headers, _, _, event_id = summary_api
    with sessions.begin() as session:
        event = session.get(Event, event_id)
        event.starts_at = datetime.now(timezone.utc) + timedelta(days=days)
        event.seats_available = seats
        event.ticket_price = Decimal("123.45")

    response = client.get(f"/api/admin/events/{event_id}/summary", headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "event_id": event_id, "confirmed_tickets": 7, "cancelled_tickets": 4,
        "seats_available": seats, "confirmed_booking_value": "20.05",
    }
    assert "revenue" not in response.text
    assert "customer" not in response.text
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == seats
        bookings = list(session.scalars(select(Booking).where(Booking.event_id == event_id)))
        assert sorted((booking.tickets, booking.total_price, booking.status.value)
                      for booking in bookings) == [
            (2, Decimal("19.95"), "confirmed"), (4, Decimal("100.00"), "cancelled"),
            (5, Decimal("0.10"), "confirmed"),
        ]


@pytest.mark.parametrize("booking_status", [None, BookingStatus.CANCELLED, BookingStatus.CONFIRMED])
def test_empty_cancelled_only_and_free_booking_summaries(summary_api, booking_status):
    client, sessions, headers, _, customer_id, event_id = summary_api
    with sessions.begin() as session:
        session.execute(delete(Booking).where(Booking.event_id == event_id))
        if booking_status is not None:
            session.add(Booking(user_id=customer_id, event_id=event_id, tickets=3,
                                total_price="0.00", status=booking_status))
    response = client.get(f"/api/admin/events/{event_id}/summary", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "event_id": event_id,
        "confirmed_tickets": 3 if booking_status == BookingStatus.CONFIRMED else 0,
        "cancelled_tickets": 3 if booking_status == BookingStatus.CANCELLED else 0,
        "seats_available": 13, "confirmed_booking_value": "0.00",
    }


def test_summary_supports_totals_larger_than_one_booking(summary_api):
    client, sessions, headers, _, customer_id, event_id = summary_api
    maximum_tickets = 2_147_483_647
    booking_value = Decimal("9999999999.99") * maximum_tickets
    with sessions.begin() as session:
        session.execute(delete(Booking).where(Booking.event_id == event_id))
        session.add_all([Booking(user_id=customer_id, event_id=event_id,
                                tickets=maximum_tickets, total_price=booking_value)
                         for _ in range(2)])
    response = client.get(f"/api/admin/events/{event_id}/summary", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "event_id": event_id, "confirmed_tickets": maximum_tickets * 2,
        "cancelled_tickets": 0, "seats_available": 13,
        "confirmed_booking_value": str(booking_value * 2),
    }


def test_summary_reflects_booking_cancellation_and_seat_additions(summary_api):
    client, _, headers, _, customer_id, event_id = summary_api
    path = f"/api/admin/events/{event_id}/summary"
    initial = client.get(path, headers=headers)
    assert initial.status_code == 200
    assert initial.json()["confirmed_booking_value"] == "20.05"
    token = create_access_token(customer_id, get_jwt_settings())
    own_headers = {"Authorization": f"Bearer {token}"}
    bookings = client.get("/api/bookings/me", headers=own_headers)
    assert bookings.status_code == 200
    booking_id = next(item["id"] for item in bookings.json()
                      if item["event_id"] == event_id and item["tickets"] == 2)
    assert client.post(f"/api/bookings/{booking_id}/cancel", headers=own_headers).status_code == 200
    assert client.post(f"/api/events/{event_id}/add-seats", headers=headers,
                       json={"seats": 10}).status_code == 200
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "event_id": event_id, "confirmed_tickets": 5, "cancelled_tickets": 6,
        "seats_available": 25, "confirmed_booking_value": "0.10",
    }


@pytest.mark.parametrize("target_id,status", [
    ("invalid", 422), ("0", 422), ("-1", 422), ("999999", 404),
])
def test_invalid_or_missing_summary_event(summary_api, target_id, status):
    client, _, headers, _, _, _ = summary_api
    response = client.get(f"/api/admin/events/{target_id}/summary", headers=headers)
    assert response.status_code == status
    if status == 404:
        assert response.json() == {"detail": "Event not found."}


def test_deleted_admin_token_cannot_read_summary(summary_api):
    client, sessions, headers, admin_id, _, event_id = summary_api
    with sessions.begin() as session:
        session.delete(session.get(User, admin_id))
    response = client.get(f"/api/admin/events/{event_id}/summary", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
