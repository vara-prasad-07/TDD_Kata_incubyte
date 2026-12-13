"""Admin event updates through HTTP and real PostgreSQL transactions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy import select

from app.models import Booking, BookingStatus, Event, User
from app.security import create_access_token, get_jwt_settings


def event_body(**changes):
    return {
        "event_code": "UPDATED", "name": "Updated conference", "venue": "New Hall",
        "category": "community meetup", "starts_at": "2031-06-01T18:00:00+05:30",
        "ticket_price": "29.95",
    } | changes


@pytest.fixture
def update_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        admin = User(email="admin@example.com", password_hash="unused", is_admin=True)
        event = Event(
            event_code="ORIGINAL", name="Original event", venue="Old Hall",
            category="conference", starts_at=datetime.fromisoformat("2030-01-01T12:00:00+00:00"),
            ticket_price=Decimal("19.95"), seats_available=100,
        )
        session.add_all([admin, event])
        session.flush()
        admin_id, event_id = admin.id, event.id
    token = create_access_token(admin_id, get_jwt_settings())
    headers = {"Authorization": f"Bearer {token}"}
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    return client, sessions, headers, admin_id, event_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_update_requires_authentication(update_api, headers):
    client, sessions, _, _, event_id = update_api
    response = client.put(f"/api/events/{event_id}", json=event_body(), headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    with sessions() as session:
        assert session.get(Event, event_id).name == "Original event"


def test_regular_user_cannot_update_event(update_api):
    client, sessions, headers, admin_id, event_id = update_api
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = False
    response = client.put(f"/api/events/{event_id}", json=event_body(), headers=headers)
    assert response.status_code == 403
    assert response.json() == {"detail": "Admin access required."}
    with sessions() as session:
        assert session.get(Event, event_id).name == "Original event"


def test_admin_updates_details_and_preserves_id_and_inventory(update_api):
    client, sessions, headers, _, event_id = update_api
    payload = event_body(event_code=" UPDATED ", name=" Updated conference ",
                         venue=" New Hall ", category=" community meetup ")
    response = client.put(f"/api/events/{event_id}", json=payload, headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data.pop("id") == event_id
    assert data.pop("seats_available") == 100
    expected = event_body()
    expected_start = datetime.fromisoformat(expected.pop("starts_at"))
    assert datetime.fromisoformat(data.pop("starts_at")) == expected_start
    assert data == expected
    with sessions() as session:
        event = session.get(Event, event_id)
        for field, value in data.items():
            assert getattr(event, field) == (Decimal(value) if field == "ticket_price" else value)
        assert event.starts_at == datetime.fromisoformat(payload["starts_at"])
        assert event.seats_available == 100


def test_update_rejects_past(update_api):
    client, _, headers, _, event_id = update_api
    payload = event_body(starts_at="2020-01-01T12:00:00+00:00")
    assert client.put(f"/api/events/{event_id}", json=payload, headers=headers).status_code == 422


def test_update_can_keep_own_code_and_allow_free_sold_out_event(update_api):
    client, sessions, headers, _, event_id = update_api
    with sessions.begin() as session:
        session.get(Event, event_id).seats_available = 0
    payload = event_body(event_code="ORIGINAL", ticket_price="0.00")
    response = client.put(f"/api/events/{event_id}", json=payload, headers=headers)
    assert response.status_code == 200
    assert response.json()["event_code"] == "ORIGINAL"
    assert response.json()["ticket_price"] == "0.00"
    assert response.json()["seats_available"] == 0


def test_missing_event_returns_404_without_creating_event(update_api):
    client, sessions, headers, _, event_id = update_api
    response = client.put(f"/api/events/{event_id + 1000}", json=event_body(), headers=headers)
    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found."}
    with sessions() as session:
        assert list(session.scalars(select(Event.id))) == [event_id]


@pytest.mark.parametrize("field,value", [
    ("event_code", ""), ("name", "  "), ("venue", ""), ("category", "x" * 51),
    ("starts_at", "invalid"), ("starts_at", "2030-01-01T12:00:00"),
    ("ticket_price", "-1"), ("ticket_price", "0.001"), ("ticket_price", "NaN"),
    ("seats_available", -1), ("seats_available", True), ("seats_available", "10"),
    ("seats_available", 0), ("seats_available", 50), ("seats_available", 100),
    ("id", 99), ("is_admin", True),
])
def test_invalid_update_changes_nothing(update_api, field, value):
    client, sessions, headers, _, event_id = update_api
    response = client.put(f"/api/events/{event_id}", headers=headers,
                          json=event_body(**{field: value}))
    assert response.status_code == 422
    with sessions() as session:
        event = session.get(Event, event_id)
        assert (event.event_code, event.name, event.seats_available) == ("ORIGINAL", "Original event", 100)


@pytest.mark.parametrize("field", list(event_body()))
def test_put_requires_every_editable_event_field(update_api, field):
    client, _, headers, _, event_id = update_api
    payload = event_body()
    payload.pop(field)
    assert client.put(f"/api/events/{event_id}", json=payload, headers=headers).status_code == 422


@pytest.mark.parametrize("event_id", ["invalid", "0", "-1"])
def test_invalid_event_id_returns_422(update_api, event_id):
    client, _, headers, _, _ = update_api
    assert client.put(f"/api/events/{event_id}", json=event_body(), headers=headers).status_code == 422


def test_duplicate_code_rolls_back_all_changes_and_allows_retry(update_api):
    client, sessions, headers, _, event_id = update_api
    other = client.post("/api/events", headers=headers,
                        json=event_body(event_code="TAKEN", seats_available=50))
    assert other.status_code == 201
    response = client.put(f"/api/events/{event_id}", headers=headers,
                          json=event_body(event_code=" TAKEN "))
    assert response.status_code == 409
    assert response.json() == {"detail": "Event code already exists."}
    with sessions() as session:
        event = session.get(Event, event_id)
        assert (event.event_code, event.name, event.seats_available) == ("ORIGINAL", "Original event", 100)
        assert session.get(Event, other.json()["id"]).event_code == "TAKEN"
    assert client.put(f"/api/events/{event_id}", headers=headers, json=event_body()).status_code == 200


def test_concurrent_updates_cannot_claim_same_code(update_api):
    client, sessions, headers, _, event_id = update_api
    other = client.post("/api/events", headers=headers,
                        json=event_body(event_code="OTHER", seats_available=50))
    assert other.status_code == 201

    def update(target_id):
        revision = client.get(f"/api/events/{target_id}", headers=headers).json()["revision"]
        return client.put(f"/api/events/{target_id}", headers={**headers, "Event-Revision": revision}, json=event_body()).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(update, [event_id, other.json()["id"]]))
    assert sorted(statuses) == [200, 409]
    with sessions() as session:
        codes = list(session.scalars(select(Event.event_code)))
        assert codes.count("UPDATED") == 1
        assert len(codes) == 2


@pytest.mark.parametrize("include_stale_seats", [False, True])
def test_previously_loaded_edit_cannot_restore_booked_seats(update_api, include_stale_seats):
    client, sessions, headers, admin_id, event_id = update_api
    with sessions.begin() as session:
        session.get(Event, event_id).seats_available = 10
    loaded = client.get(f"/api/events/{event_id}", headers=headers)
    assert loaded.status_code == 200
    payload = {field: loaded.json()[field] for field in event_body()}
    payload["name"] = "Renamed after booking"
    if include_stale_seats:
        payload["seats_available"] = loaded.json()["seats_available"]
    booking = client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": 2})
    assert booking.status_code == 201

    response = client.put(f"/api/events/{event_id}", headers=headers, json=payload)

    assert response.status_code == (422 if include_stale_seats else 200)
    if include_stale_seats:
        assert any(error["loc"] == ["body", "seats_available"]
                   and error["type"] == "extra_forbidden" for error in response.json()["detail"])
    else:
        assert response.json()["seats_available"] == 8
    with sessions() as session:
        saved = session.get(Event, event_id)
        assert saved.seats_available == 8
        assert saved.name == ("Original event" if include_stale_seats else "Renamed after booking")
        saved_booking = session.get(Booking, booking.json()["id"])
        assert saved_booking.user_id == admin_id
        assert saved_booking.tickets == 2
        assert saved_booking.total_price == Decimal("39.90")
        assert saved_booking.status == BookingStatus.CONFIRMED


@pytest.mark.parametrize("operation,expected_seats", [("book", 98), ("add-seats", 103), ("cancel", 100)])
def test_concurrent_detail_edit_preserves_inventory_changes(update_api, operation, expected_seats):
    client, sessions, headers, _, event_id = update_api
    if operation == "cancel":
        booking = client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": 2})
        assert booking.status_code == 201
        path = f"/api/bookings/{booking.json()['id']}/cancel"
        body = None
    else:
        path = f"/api/events/{event_id}/{operation}"
        body = {"tickets": 2} if operation == "book" else {"seats": 3}
    barrier = Barrier(2)

    def edit():
        barrier.wait(timeout=10)
        return client.put(f"/api/events/{event_id}", headers=headers, json=event_body())

    def change_inventory():
        barrier.wait(timeout=10)
        return client.post(path, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        edit_future = pool.submit(edit)
        inventory_future = pool.submit(change_inventory)
        edited, changed = edit_future.result(), inventory_future.result()
    assert edited.status_code == 200
    if operation == "book" and changed.status_code == 409:
        # The edit acquired the lock first. The old price is no longer valid.
        assert "Event changed" in changed.json()["detail"]
        expected_seats = 100
    else:
        assert changed.status_code == (201 if operation == "book" else 200)
    with sessions() as session:
        saved = session.get(Event, event_id)
        assert saved.name == "Updated conference"
        assert saved.seats_available == expected_seats
