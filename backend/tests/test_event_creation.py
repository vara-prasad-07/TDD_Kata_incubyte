"""Admin event creation through HTTP, with real PostgreSQL constraints."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import Event, User
from app.security import create_access_token, get_jwt_settings


def event_body(**changes):
    return {
        "event_code": "CONF-001",
        "name": "Python Conference",
        "venue": "City Hall",
        "category": "conference",
        "starts_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "ticket_price": "19.95",
        "seats_available": 100,
    } | changes


@pytest.fixture
def event_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        admin = User(email="admin@example.com", password_hash="unused", is_admin=True)
        session.add(admin)
        session.flush()
        admin_id = admin.id
    token = create_access_token(admin_id, get_jwt_settings())
    return client, sessions, {"Authorization": f"Bearer {token}"}, admin_id


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_event_creation_requires_valid_authentication(event_api, headers):
    client, sessions, _, _ = event_api
    response = client.post("/api/events", json=event_body(), headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 0


def test_regular_user_cannot_create_event(event_api):
    client, sessions, headers, admin_id = event_api
    with sessions.begin() as session:
        session.get(User, admin_id).is_admin = False
    response = client.post("/api/events", json=event_body(), headers=headers)
    assert response.status_code == 403
    assert response.json() == {"detail": "Admin access required."}
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 0


def test_admin_creates_event_and_persists_all_fields(event_api):
    client, sessions, headers, _ = event_api
    payload = event_body(
        event_code="  CONF-001  ", name="  Python Conference  ",
        venue="  City Hall  ", category="  conference  ",
        starts_at="2030-06-01T18:00:00+05:30",
    )
    response = client.post("/api/events", json=payload, headers=headers)
    assert response.status_code == 201
    data = response.json()
    assert set(data) == {"id", *payload}
    assert data["event_code"] == "CONF-001"
    assert data["name"] == "Python Conference"
    assert data["venue"] == "City Hall"
    assert data["category"] == "conference"
    assert data["ticket_price"] == "19.95"
    assert data["seats_available"] == 100
    expected_start = datetime.fromisoformat(payload["starts_at"])
    assert datetime.fromisoformat(data["starts_at"]) == expected_start
    with sessions() as session:
        event = session.get(Event, data["id"])
        assert event is not None
        assert event.event_code == data["event_code"]
        assert event.name == data["name"]
        assert event.venue == data["venue"]
        assert event.category == data["category"]
        assert event.ticket_price == Decimal("19.95")
        assert event.seats_available == 100
        assert event.starts_at == expected_start


def test_free_sold_out_and_custom_category_event_is_valid(event_api):
    client, sessions, headers, _ = event_api
    response = client.post("/api/events", headers=headers, json=event_body(
        ticket_price="0.00", seats_available=0, category="community meetup",
    ))
    assert response.status_code == 201
    with sessions() as session:
        event = session.get(Event, response.json()["id"])
        assert event.ticket_price == Decimal("0.00")
        assert event.seats_available == 0
        assert event.category == "community meetup"


def test_creation_rejects_past(event_api):
    client, _, headers, _ = event_api
    response = client.post("/api/events", headers=headers, json=event_body(
        starts_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
    ))
    assert response.status_code == 422


@pytest.mark.parametrize("field,value", [
    ("event_code", ""), ("event_code", "x" * 51),
    ("name", "  "), ("name", "x" * 201),
    ("venue", "\t"), ("venue", "x" * 256),
    ("category", ""), ("category", "x" * 51),
    ("starts_at", "not-a-date"), ("starts_at", "2030-06-01T18:00:00"),
    ("starts_at", None),
    ("ticket_price", "-0.01"), ("ticket_price", "0.001"),
    ("ticket_price", "10000000000.00"), ("ticket_price", "NaN"),
    ("ticket_price", "Infinity"), ("ticket_price", True),
    ("seats_available", -1), ("seats_available", 1.5),
    ("seats_available", "10"), ("seats_available", True),
    ("seats_available", 2_147_483_648),
    ("id", 1), ("is_admin", True),
])
def test_invalid_event_is_rejected_without_writes(event_api, field, value):
    client, sessions, headers, _ = event_api
    response = client.post("/api/events", json=event_body(**{field: value}), headers=headers)
    assert response.status_code == 422
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 0


@pytest.mark.parametrize("field", list(event_body()))
def test_every_event_field_is_required(event_api, field):
    client, sessions, headers, _ = event_api
    payload = event_body()
    payload.pop(field)
    assert client.post("/api/events", json=payload, headers=headers).status_code == 422
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 0


def test_duplicate_code_returns_409_and_preserves_original_event(event_api):
    client, sessions, headers, _ = event_api
    first = client.post("/api/events", json=event_body(), headers=headers)
    assert first.status_code == 201
    duplicate = client.post("/api/events", headers=headers, json=event_body(
        event_code=" CONF-001 ", name="Duplicate", seats_available=10,
    ))
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Event code already exists."}
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 1
        original = session.get(Event, first.json()["id"])
        assert original.name == "Python Conference"
        assert original.seats_available == 100
    assert client.post("/api/events", headers=headers,
                       json=event_body(event_code="CONF-002")).status_code == 201


def test_concurrent_duplicate_code_creates_exactly_one_event(event_api):
    client, sessions, headers, _ = event_api

    def create_event(_):
        return client.post("/api/events", json=event_body(), headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(create_event, range(2)))
    assert sorted(statuses) == [201, 409]
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 1


def test_event_image_lifecycle(event_api):
    client, sessions, headers, _ = event_api
    png = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
           "AAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    body = event_body()
    created = client.post("/api/events", headers=headers, json=body | {"image": png})
    assert created.status_code == 201
    url = created.json()["image_url"]
    path = f"/api/events/{created.json()['id']}"
    assert client.get(url).headers["content-type"] == "image/webp"
    assert client.get(url).content.startswith(b"RIFF")
    assert client.get(url + "a").status_code == 404
    listing = client.get("/api/events", headers=headers).json()[0]
    assert listing["image_url"] == url and "image" not in listing
    revision = client.get(path, headers=headers).json()["revision"]
    del body["seats_available"]
    assert client.put(path, headers=headers, json=body).json()["image_url"] == url
    removed = client.put(path, headers=headers, json=body | {"image": None})
    assert removed.status_code == 200 and "image_url" not in removed.json()
    assert client.get(url).status_code == 404
    assert client.get(path, headers=headers).json()["revision"] != revision


def test_invalid_image_rejected(event_api):
    client, _, headers, _ = event_api
    for image in ["data:image/png;base64,ZmFrZQ==", "data:image/svg+xml;base64,PHN2Zy8+"]:
        response = client.post("/api/events", headers=headers, json=event_body(image=image))
        assert response.status_code == 422


def test_editor_can_reuse_historical_categories(event_api):
    client, sessions, headers, _ = event_api
    with sessions.begin() as session:
        session.add(Event(**event_body(starts_at=datetime.now(timezone.utc) - timedelta(days=1))))
    path = "/api/events/categories"
    assert client.get(path, headers=headers).json() == []
    assert client.get(path + "?include_past=true", headers=headers).json() == ["conference"]


def test_city_filters_before_paging_and_preserves_legacy_events(event_api):
    client, _, headers, _ = event_api
    for code, city, category in [
        ("A", " Mumbai ", "Music"), ("B", "Mumbai", "Art"),
        ("C", "Navi Mumbai", "Comedy"), ("D", None, "Legacy"),
    ]:
        body = event_body(event_code=code, category=category)
        if city:
            body["city"] = city
        result = client.post("/api/events", headers=headers, json=body)
        assert result.status_code == 201
    base = "/api/events"
    assert len(client.get(base, headers=headers).json()) == 4
    page = client.get(base + "?city=mUmBaI&page=2&page_size=1", headers=headers).json()
    assert page["total"] == 2 and page["items"][0]["city"] == "Mumbai"
    results = client.get(base + "/search?city=Mumbai&category=Art", headers=headers).json()
    assert [event["event_code"] for event in results] == ["B"]
    assert client.get(base + "/categories?city=Mumbai", headers=headers).json() == ["Art", "Music"]
    assert client.get(base + "?city=%20", headers=headers).status_code == 422
    assert client.get(base + "/cities", headers=headers).json() == ["Mumbai", "Navi Mumbai"]


def test_city_edit_changes_revision_and_omission_keeps_city(event_api):
    client, _, headers, _ = event_api
    body = event_body()
    created = client.post("/api/events", headers=headers, json=body).json()
    path = f"/api/events/{created['id']}"
    original = client.get(path, headers=headers).json()["revision"]
    del body["seats_available"]
    assert client.put(path, headers=headers, json=body | {"city": "Pune"}).status_code == 200
    assert client.get(path, headers=headers).json()["revision"] != original
    assert client.put(path, headers=headers, json=body).json()["city"] == "Pune"
