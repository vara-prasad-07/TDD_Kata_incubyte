"""Pagination contracts exercised against populated PostgreSQL schemas."""

from datetime import timedelta

import pytest
from sqlalchemy import event as sql_event

from app.models import Booking, BookingStatus, Event, User


@pytest.fixture
def catalog(seats_api):
    client, sessions, headers, owner, event_id = seats_api
    with sessions.begin() as db:
        start = db.get(Event, event_id).starts_at
        other = User(email="other@example.com", password_hash="unused")
        db.add(other)
        db.flush()
        for i in range(24):
            show = Event(
                event_code=f"SHOW-{i}",
                name=f"Show {i}",
                category="Music" if i < 23 else "Dance",
                venue="Arena",
                starts_at=start if i != 23 else start - timedelta(days=2),
                ticket_price=24 - i,
                seats_available=i,
            )
            db.add(show)
            db.flush()
            db.add(
                Booking(
                    user_id=owner,
                    event_id=show.id,
                    tickets=1,
                    total_price=10,
                    booked_at=start - timedelta(days=3),
                    status=BookingStatus.CANCELLED
                    if i == 0
                    else BookingStatus.CONFIRMED,
                )
            )
        db.add(Booking(user_id=other.id, event_id=event_id, tickets=1, total_price=20))
    return client, sessions, headers, owner


def test_event_pages_are_bounded_stable_and_filtered_before_slicing(catalog):
    client, _, headers, _ = catalog
    assert len(client.get("/api/events", headers=headers).json()) == 20

    def get(path):
        return client.get("/api/events" + path, headers=headers).json()

    first = get("?page=1&page_size=2")
    second = get("?page=2&page_size=2")
    assert first["total"] == second["total"] == 24
    assert [e["event_code"] for e in first["items"] + second["items"]] == [
        "MORE-SEATS",
        "SHOW-0",
        "SHOW-1",
        "SHOW-2",
    ]
    page = get("/search?category=Music&sort=low&page_size=2&page=2")
    assert (page["page"], page["page_size"], page["total"]) == (2, 2, 23)
    assert [e["event_code"] for e in page["items"]] == ["SHOW-20", "SHOW-19"]
    assert get("/search?q=show-2&status=available&page=1")["total"] == 4
    far = get("/search?page=999")
    assert far["items"] == [] and far["total"] == 25
    assert get("?page=1&sort=high")["items"][0]["ticket_price"] == "24.00"
    assert set(get("/categories")) == {"Music", "conference"}


def fetch_page(client, sessions, headers, path):
    """Guard against extra count requests and per-row lazy loading."""
    queries = []
    engine = sessions.kw["bind"]

    def capture(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)

    sql_event.listen(engine, "before_cursor_execute", capture)
    try:
        response = client.get(path, headers=headers)
    finally:
        sql_event.remove(engine, "before_cursor_execute", capture)
    assert len(queries) == 2  # authentication and one page, including counts and events
    assert response.status_code == 200
    assert "LIMIT" in queries[-1]
    return response.json()


def test_admin_booking_page_reads_customer_and_count_in_same_query(catalog):
    client, sessions, headers, _ = catalog
    with sessions() as session:
        event_id = session.query(Event.id).filter_by(event_code="SHOW-1").scalar()
    page = fetch_page(
        client, sessions, headers, f"/api/admin/events/{event_id}/bookings?page=1"
    )
    assert page["total"] == 1
    assert page["items"][0]["customer"]["email"] == "admin@example.com"


def test_history_fetches_only_the_owners_page_with_event_and_counts(catalog):
    client, sessions, headers, owner = catalog
    page = fetch_page(
        client, sessions, headers, "/api/bookings/me?group=upcoming&page=2&page_size=3"
    )
    assert page["counts"] == {"upcoming": 22, "past": 1, "cancelled": 1}
    assert page["total"] == 22
    assert [b["event"]["event_code"] for b in page["items"]] == [
        "SHOW-19",
        "SHOW-18",
        "SHOW-17",
    ]
    assert all(b["user_id"] == owner for b in page["items"])
    for group, code in [("past", "SHOW-23"), ("cancelled", "SHOW-0")]:
        result = client.get("/api/bookings/me?group=" + group, headers=headers).json()
        assert [b["event"]["event_code"] for b in result["items"]] == [code]
    far = client.get("/api/bookings/me?page=999", headers=headers).json()
    assert far["items"] == [] and far["total"] == 24


def test_dashboard_counts_all_upcoming_but_returns_only_five(catalog):
    client, sessions, headers, owner = catalog
    path = "/api/admin/events/dashboard"
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data.pop("items")) == 5
    assert data == {"upcoming": 24, "week": 24, "available": 258, "sold": 1}
    with sessions.begin() as db:
        db.get(User, owner).is_admin = False
    assert client.get(path, headers=headers).status_code == 403


@pytest.mark.parametrize(
    "path", ["/api/events", "/api/events/search", "/api/bookings/me"]
)
def test_invalid_page_bounds(seats_api, path):
    client, _, headers, _, _ = seats_api
    for query in ("page=0", "page_size=101", "page_size=0", "page=2147483648"):
        assert client.get(path + "?" + query, headers=headers).status_code == 422
