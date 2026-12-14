"""Admin event deletion preserves booking history."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from psycopg.errors import ForeignKeyViolation, RestrictViolation
from sqlalchemy.exc import IntegrityError

from app.models import Booking, BookingStatus, Event, User
from app.security import create_access_token, get_jwt_settings
from app.services.event import EventHasBookingsError, delete_event


@pytest.mark.parametrize("violation", [ForeignKeyViolation, RestrictViolation])
@pytest.mark.parametrize(
    "constraint, expected",
    [("bookings_event_id_fkey", EventHasBookingsError), ("other_fkey", IntegrityError)],
)
def test_delete_translates_only_booking_constraint_errors(violation, constraint, expected):
    session = Mock()
    session.scalar.return_value = 0  # No active checkout holds.
    cause = Mock(spec=violation)
    cause.diag.constraint_name = constraint
    session.commit.side_effect = IntegrityError("DELETE", {}, cause)

    with pytest.raises(expected):
        delete_event(session, 1)
    session.rollback.assert_called_once()


@pytest.fixture
def delete_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        admin = User(email="admin@example.com", password_hash="unused", is_admin=True)
        event = Event(
            event_code="DELETE-ME", name="Conference", venue="City Hall",
            category="conference", starts_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
            ticket_price="19.95", seats_available=100,
        )
        session.add_all([admin, event])
        session.flush()
        admin_id, event_id = admin.id, event.id
    token = create_access_token(admin_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, admin_id, event_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_delete_requires_authentication(delete_api, headers):
    client, sessions, _, _, event_id = delete_api
    response = client.delete(f"/api/events/{event_id}", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    with sessions() as session:
        assert session.get(Event, event_id) is not None


def test_regular_user_cannot_delete_event(delete_api):
    client, sessions, headers, admin_id, event_id = delete_api
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = False
    response = client.delete(f"/api/events/{event_id}", headers=headers)
    assert response.status_code == 403
    assert response.json() == {"detail": "Admin access required."}
    with sessions() as session:
        assert session.get(Event, event_id) is not None


def test_admin_deletes_event_and_repeat_returns_404(delete_api):
    client, sessions, headers, _, event_id = delete_api
    response = client.delete(f"/api/events/{event_id}", headers=headers)
    assert response.status_code == 204
    assert response.content == b""
    with sessions() as session:
        assert session.get(Event, event_id) is None
    assert client.get("/api/events/search", headers=headers).json() == []
    repeated = client.delete(f"/api/events/{event_id}", headers=headers)
    assert repeated.status_code == 404
    assert repeated.json() == {"detail": "Event not found."}


def test_missing_event_returns_404_and_preserves_existing_event(delete_api):
    client, sessions, headers, _, event_id = delete_api
    response = client.delete(f"/api/events/{event_id + 1000}", headers=headers)
    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found."}
    with sessions() as session:
        assert session.get(Event, event_id) is not None


@pytest.mark.parametrize("event_id", ["invalid", "0", "-1"])
def test_invalid_delete_id_returns_422(delete_api, event_id):
    client, _, headers, _, _ = delete_api
    assert client.delete(f"/api/events/{event_id}", headers=headers).status_code == 422


@pytest.mark.parametrize("booking_status", [BookingStatus.CONFIRMED, BookingStatus.CANCELLED])
def test_event_with_booking_cannot_be_deleted(delete_api, booking_status):
    client, sessions, headers, admin_id, event_id = delete_api
    with sessions.begin() as session:
        booking = Booking(user_id=admin_id, event_id=event_id, tickets=2,
                          total_price="39.90", status=booking_status)
        session.add(booking)
        session.flush()
        booking_id = booking.id

    response = client.delete(f"/api/events/{event_id}", headers=headers)

    assert response.status_code == 409
    assert response.json() == {"detail": "Booking history prevents deletion. Use Cancel event for an active upcoming event."}
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 100
        saved = session.get(Booking, booking_id)
        assert saved.event_id == event_id
        assert saved.status == booking_status
        assert saved.tickets == 2
        assert str(saved.total_price) == "39.90"


def test_concurrent_deletes_remove_event_once(delete_api):
    client, sessions, headers, _, event_id = delete_api

    def delete(_):
        return client.delete(f"/api/events/{event_id}", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(delete, range(2)))
    assert sorted(statuses) == [204, 404]
    with sessions() as session:
        assert session.get(Event, event_id) is None


def test_cancel_event_closes_sales_and_preserves_history(delete_api):
    client, _, headers, _, event_id = delete_api
    url = f"/api/events/{event_id}"
    for tickets in [1, 2]:
        booking = client.post(url + "/book", headers=headers, json={"tickets": tickets})
        assert booking.status_code == 201
        if tickets == 1:
            path = f"/api/bookings/{booking.json()['id']}/cancel"
            assert client.post(path, headers=headers).status_code == 200

    result = client.post(url + "/cancel", headers=headers)
    assert result.status_code == 200
    assert result.json()["cancelled_at"]
    assert result.json()["seats_available"] == 0
    repeated = client.post(url + "/cancel", headers=headers).json()
    assert datetime.fromisoformat(repeated["cancelled_at"]) == datetime.fromisoformat(
        result.json()["cancelled_at"]
    )
    assert client.get("/api/events", headers=headers).json() == []
    assert client.get("/api/events/search?status=upcoming", headers=headers).json() == []
    archived = client.get("/api/events/search?status=cancelled", headers=headers).json()
    assert [e["id"] for e in archived] == [event_id]
    assert client.post(url + "/book", headers=headers, json={"tickets": 1}).status_code == 409
    assert client.post(url + "/add-seats", headers=headers, json={"seats": 1}).status_code == 409
    assert client.delete(url, headers=headers).status_code == 409
    history = client.get("/api/bookings/me?group=cancelled&page=1", headers=headers).json()
    assert history["affected_bookings"] == 1
    assert history["counts"] == {"upcoming": 0, "past": 0, "cancelled": 2}
    newest, earlier = history["items"]
    assert newest["cancelled_by_event"] is True
    assert newest["total_price"] == "39.90"
    assert "cancelled_by_event" not in earlier


def test_event_cancellation_requires_admin_and_future_event(delete_api):
    client, sessions, headers, admin_id, event_id = delete_api
    url = f"/api/events/{event_id}/cancel"
    assert client.post(url).status_code == 401
    assert client.post(f"/api/events/{event_id + 1}/cancel", headers=headers).status_code == 404
    with sessions.begin() as session:
        session.get(Event, event_id).starts_at = datetime(2001, 1, 1, tzinfo=timezone.utc)
    assert client.post(url, headers=headers).status_code == 409
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = False
    assert client.post(url, headers=headers).status_code == 403


def test_sale_racing_event_cancellation_never_leaves_valid_tickets(delete_api):
    client, sessions, headers, _, event_id = delete_api
    url = f"/api/events/{event_id}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        sale = pool.submit(client.post, url + "/book", headers=headers, json={"tickets": 2})
        cancel = pool.submit(client.post, url + "/cancel", headers=headers)
        assert cancel.result().status_code == 200
        sale_status = sale.result().status_code
        assert sale_status in (201, 409)
    with sessions() as session:
        event = session.get(Event, event_id)
        assert event.seats_available == 0
        assert len(event.bookings) == (1 if sale_status == 201 else 0)
        assert all(b.status == BookingStatus.CANCELLED for b in event.bookings)
