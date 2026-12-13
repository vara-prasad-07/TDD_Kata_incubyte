"""Admin event booking pages enforce permissions and limit customer fields."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.models import Booking, BookingStatus, Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def event_bookings_api(auth_api):
    client, sessions = auth_api
    now = datetime.now(timezone.utc)
    with sessions.begin() as session:
        admin = User(email="admin@example.com", password_hash="admin-private-hash", is_admin=True)
        customer = User(email="customer@example.com", password_hash="customer-private-hash")
        events = [Event(
            event_code=code, name="Conference", venue="City Hall", category="conference",
            starts_at=now - timedelta(days=1), ticket_price="50.00", seats_available=0,
        ) for code in ["TARGET", "OTHER", "EMPTY"]]
        session.add_all([admin, customer, *events])
        session.flush()
        bookings = [Booking(
            user_id=customer.id if index % 2 == 0 else admin.id,
            event_id=events[0].id, tickets=index + 1,
            total_price=Decimal("19.95") * (index + 1),
            booked_at=now + timedelta(seconds=seconds), status=booking_status,
        ) for index, (seconds, booking_status) in enumerate([
            (-2, BookingStatus.CONFIRMED), (-1, BookingStatus.CANCELLED),
            (0, BookingStatus.CONFIRMED), (0, BookingStatus.CANCELLED),
            (1, BookingStatus.CONFIRMED),
        ])]
        session.add_all(bookings)
        session.add(Booking(user_id=customer.id, event_id=events[1].id,
                            tickets=1, total_price="99.00"))
        session.flush()
        ids = [booking.id for booking in reversed(bookings)]
        admin_id, customer_id = admin.id, customer.id
        event_id, empty_id = events[0].id, events[2].id
    token = create_access_token(admin_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, admin_id, customer_id, event_id, empty_id, ids


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_admin_event_bookings_requires_authentication(event_bookings_api, headers):
    client, _, _, _, _, event_id, _, _ = event_bookings_api
    response = client.get(f"/api/admin/events/{event_id}/bookings", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_admin_role_is_checked_on_every_request(event_bookings_api):
    client, sessions, headers, admin_id, _, event_id, _, _ = event_bookings_api
    path = f"/api/admin/events/{event_id}/bookings"
    assert client.get(path, headers=headers).status_code == 200
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = False
    for target in [path, "/api/admin/events/999999/bookings"]:
        response = client.get(target, headers=headers)
        assert response.status_code == 403
        assert response.json() == {"detail": "Admin access required."}
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = True
    assert client.get(path, headers=headers).status_code == 200


def test_regular_customer_cannot_list_even_their_own_event_bookings(event_bookings_api):
    client, _, _, _, customer_id, event_id, _, _ = event_bookings_api
    token = create_access_token(customer_id, get_jwt_settings())
    response = client.get(f"/api/admin/events/{event_id}/bookings",
                          headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert response.json() == {"detail": "Admin access required."}


def test_lists_only_target_event_with_minimal_customer_details(event_bookings_api):
    client, sessions, headers, _, customer_id, event_id, _, ids = event_bookings_api
    response = client.get(f"/api/admin/events/{event_id}/bookings", headers=headers)
    assert response.status_code == 200
    data = response.json()
    items = data.pop("items")
    assert data == {"total": 5, "page": 1, "page_size": 20}
    assert [item["id"] for item in items] == ids
    assert all(item["event_id"] == event_id for item in items)
    assert {item["status"] for item in items} == {"confirmed", "cancelled"}
    booked_at = items[0].pop("booked_at")
    assert items[0] == {
        "id": ids[0], "event_id": event_id, "tickets": 5,
        "total_price": "99.75", "status": "confirmed",
        "customer": {"id": customer_id, "email": "customer@example.com"},
    }
    for item in items:
        assert set(item["customer"]) == {"id", "email"}
    assert "password" not in response.text
    assert "is_admin" not in response.text
    assert "created_at" not in response.text
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 0
        saved = session.get(Booking, ids[0])
        assert saved.total_price == Decimal("99.75")
        assert saved.status == BookingStatus.CONFIRMED
        assert datetime.fromisoformat(booked_at) == saved.booked_at


@pytest.mark.parametrize("status_filter,indices", [
    (None, [0, 1, 2, 3, 4]), ("confirmed", [0, 2, 4]), ("cancelled", [1, 3]),
])
def test_status_filters_apply_before_count_and_pagination(event_bookings_api, status_filter, indices):
    client, _, headers, _, _, event_id, _, ids = event_bookings_api
    path = f"/api/admin/events/{event_id}/bookings"
    params = {"page_size": 2}
    if status_filter is not None:
        params["status"] = status_filter
    actual = []
    for page in range(1, 4):
        response = client.get(path, headers=headers, params={**params, "page": page})
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == len(indices)
        assert data["page"] == page
        assert data["page_size"] == 2
        expected = [ids[index] for index in indices][(page - 1) * 2:page * 2]
        assert [item["id"] for item in data["items"]] == expected
        actual.extend(item["id"] for item in data["items"])
    assert actual == [ids[index] for index in indices]


@pytest.mark.parametrize("params", [{}, {"status": "confirmed"}, {"status": "cancelled"}])
def test_existing_event_without_bookings_returns_empty_page(event_bookings_api, params):
    client, _, headers, _, _, _, empty_id, _ = event_bookings_api
    response = client.get(f"/api/admin/events/{empty_id}/bookings", headers=headers, params=params)
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "page": 1, "page_size": 20}


@pytest.mark.parametrize("params", [
    {"page": 0}, {"page": -1}, {"page": "invalid"}, {"page": "1.5"},
    {"page": 2_147_483_648}, {"page_size": 0}, {"page_size": -1},
    {"page_size": 101}, {"page_size": "invalid"}, {"status": "pending"}, {"status": ""},
])
def test_invalid_pagination_or_status_returns_422(event_bookings_api, params):
    client, _, headers, _, _, event_id, _, _ = event_bookings_api
    response = client.get(f"/api/admin/events/{event_id}/bookings", headers=headers, params=params)
    assert response.status_code == 422


@pytest.mark.parametrize("target_id,status", [
    ("invalid", 422), ("0", 422), ("-1", 422), ("999999", 404),
])
def test_invalid_or_missing_event(event_bookings_api, target_id, status):
    client, _, headers, _, _, _, _, _ = event_bookings_api
    response = client.get(f"/api/admin/events/{target_id}/bookings", headers=headers)
    assert response.status_code == status
    if status == 404:
        assert response.json() == {"detail": "Event not found."}


def test_maximum_page_size_and_far_page_are_supported(event_bookings_api):
    client, _, headers, _, _, event_id, _, ids = event_bookings_api
    path = f"/api/admin/events/{event_id}/bookings"
    response = client.get(path, headers=headers, params={"page_size": 100})
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == ids
    far = client.get(path, headers=headers, params={"page": 2_147_483_647, "page_size": 100})
    assert far.status_code == 200
    assert far.json() == {"items": [], "total": 5, "page": 2_147_483_647, "page_size": 100}
