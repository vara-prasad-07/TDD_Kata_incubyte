"""Authenticated event search with real PostgreSQL filtering."""

from datetime import datetime

import pytest

from app.models import Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def search_api(auth_api):
    client, sessions = auth_api
    with sessions.begin() as session:
        user = User(email="search@example.com", password_hash="unused")
        session.add(user)
        session.flush()
        token = create_access_token(user.id, get_jwt_settings())
        # Deliberately insert out of chronological order.
        for code, name, venue, category, date, price in [
            ("WORKSHOP", "Python Workshop", "City Hall", "conference", "2030-06-03T12:00:00Z", "50.00"),
            ("CONCERT", "Jazz Night", "Music Arena", "concert", "2030-06-01T12:00:00Z", "0.00"),
            ("CONF", "Python 100%_Live", "City Hall", "conference", "2030-06-02T12:00:00Z", "19.95"),
            ("PAST", "Past Python", "Old Hall", "conference", "2020-01-01T12:00:00Z", "10.00"),
        ]:
            session.add(Event(
                event_code=code, name=name, venue=venue, category=category,
                starts_at=datetime.fromisoformat(date.replace("Z", "+00:00")),
                ticket_price=price, seats_available=0,
            ))
    return client, {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"Authorization": "Basic abc"},
])
def test_search_requires_authentication(auth_api, headers):
    client, _ = auth_api
    response = client.get("/api/events/search", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("params,codes", [
    ({}, ["PAST", "CONCERT", "CONF", "WORKSHOP"]),
    ({"name": "  pYtHoN  "}, ["PAST", "CONF", "WORKSHOP"]),
    ({"venue": "  CITY  "}, ["CONF", "WORKSHOP"]),
    ({"category": "  CONFERENCE  "}, ["PAST", "CONF", "WORKSHOP"]),
    ({"category": "conf"}, []),
    ({"name": "%_"}, ["CONF"]),
    ({"venue": "%"}, []),
    ({"date_from": "2030-06-02T17:30:00+05:30"}, ["CONF", "WORKSHOP"]),
    ({"date_to": "2030-06-01T12:00:00Z"}, ["PAST", "CONCERT"]),
    ({"date_from": "2030-06-02T12:00:00Z", "date_to": "2030-06-02T12:00:00Z"}, ["CONF"]),
    ({"min_price": "19.95"}, ["CONF", "WORKSHOP"]),
    ({"max_price": "0"}, ["CONCERT"]),
    ({"min_price": "19.95", "max_price": "19.95"}, ["CONF"]),
    ({"name": "Python", "venue": "City", "category": "conference",
      "date_from": "2030-06-01T00:00:00Z", "date_to": "2030-06-04T00:00:00Z",
      "min_price": "10", "max_price": "20"}, ["CONF"]),
    ({"name": "Python", "category": "concert"}, []),
    ({"name": "missing event"}, []),
])
def test_search_filters_and_orders_events(search_api, params, codes):
    client, headers = search_api
    response = client.get("/api/events/search", params=params, headers=headers)
    assert response.status_code == 200
    events = response.json()
    assert [event["event_code"] for event in events] == codes
    for event in events:
        assert set(event) == {
            "id", "event_code", "name", "venue", "category", "starts_at",
            "ticket_price", "seats_available",
        }
        assert isinstance(event["ticket_price"], str)


@pytest.mark.parametrize("params", [
    {"name": "  "}, {"venue": ""}, {"category": ""},
    {"date_from": "invalid"}, {"date_to": "2030-06-01T12:00:00"},
    {"date_from": "2030-06-03T00:00:00Z", "date_to": "2030-06-01T00:00:00Z"},
    {"min_price": "-1"}, {"max_price": "-1"}, {"min_price": "bad"},
    {"max_price": "NaN"}, {"max_price": "Infinity"},
    {"min_price": "20", "max_price": "10"},
])
def test_invalid_search_filters_return_422(search_api, params):
    client, headers = search_api
    response = client.get("/api/events/search", params=params, headers=headers)
    assert response.status_code == 422


@pytest.mark.parametrize("unknown", ["min_prce", "pageSize", "unexpected"])
def test_unknown_search_filter_is_reported_even_with_valid_filters(search_api, unknown):
    client, headers = search_api
    result = client.get(
        "/api/events/search",
        params={"category": "conference", "page": 1, unknown: "10"},
        headers=headers,
    )
    assert result.status_code == 422
    assert any(
        error["loc"] == ["query", unknown] and error["type"] == "extra_forbidden"
        for error in result.json()["detail"]
    )
