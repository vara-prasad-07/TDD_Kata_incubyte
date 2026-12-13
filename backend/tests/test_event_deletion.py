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
@pytest.mark.parametrize("constraint", ["bookings_event_id_fkey", "other_fkey"])
def test_delete_translates_only_booking_constraint_errors(violation, constraint):
    session = Mock()
    cause = Mock(spec=violation)
    cause.diag.constraint_name = constraint
    session.commit.side_effect = IntegrityError("DELETE", {}, cause)

    expected = EventHasBookingsError if constraint == "bookings_event_id_fkey" else IntegrityError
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
    assert response.json() == {"detail": "Cannot delete an event with bookings."}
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
