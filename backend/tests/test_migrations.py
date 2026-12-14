"""Exercise upgrades from the schema that predates both SQL migrations."""

from decimal import Decimal

import pytest
from sqlalchemy import inspect, text

from app.models import Booking, Event, User
from migrate import upgrade
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def legacy_api(empty_api):
    client, sessions, engine, schema = empty_api
    with engine.begin() as conn:
        conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        conn.exec_driver_sql("""
            CREATE TABLE users (
                id SERIAL PRIMARY KEY, email VARCHAR(254) UNIQUE NOT NULL,
                password_hash VARCHAR(255) NOT NULL, is_admin BOOLEAN NOT NULL DEFAULT false,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
            CREATE TABLE events (
                id SERIAL PRIMARY KEY, event_code VARCHAR(50) UNIQUE NOT NULL,
                name VARCHAR(200) NOT NULL, venue VARCHAR(255) NOT NULL,
                category VARCHAR(50) NOT NULL, starts_at TIMESTAMPTZ NOT NULL,
                ticket_price NUMERIC(12,2) NOT NULL, seats_available INTEGER NOT NULL
            );
            CREATE TABLE bookings (
                id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE RESTRICT,
                tickets INTEGER NOT NULL, total_price NUMERIC(18,2) NOT NULL,
                booked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                status VARCHAR(9) NOT NULL DEFAULT 'confirmed'
            );
            INSERT INTO users (email,password_hash,is_admin) VALUES ('admin@example.com','unused',true);
            INSERT INTO events (event_code,name,venue,category,starts_at,ticket_price,seats_available)
            VALUES ('OLD','Show','Hall','Music',now()+interval '1 day',19.95,5),
                   ('MAX','Big show','Hall','Music',now()+interval '1 day',9999999999.99,2147483647);
            INSERT INTO bookings (user_id,event_id,tickets,total_price) VALUES (1,1,2,39.90);
        """)
    token = create_access_token(1, get_jwt_settings())
    return client, sessions, engine, schema, {"Authorization": f"Bearer {token}"}


def test_upgrade_preserves_history_and_supports_maximum_total(legacy_api):
    client, sessions, engine, schema, headers = legacy_api

    upgrade(engine, schema)
    with sessions() as session:
        assert session.get(Event, 1).cancelled_at is None
        assert session.get(Booking, 1).cancelled_by_event is False
        assert session.get(Booking, 1).total_price == Decimal("39.90")
    headers["Event-Revision"] = client.get("/api/events/2", headers=headers).json()[
        "revision"
    ]
    result = client.post(
        "/api/events/2/book", headers=headers, json={"tickets": 2147483647}
    )
    assert result.status_code == 201
    assert result.json()["total_price"] == "21474836469978525163.53"


@pytest.mark.parametrize(
    "action,field,status,remaining",
    [("book", "tickets", 201, 3), ("add-seats", "seats", 200, 7)],
)
def test_repeated_upgrade_preserves_replay_results(
    legacy_api, action, field, status, remaining
):
    client, sessions, engine, schema, headers = legacy_api

    upgrade(engine, schema)
    headers["Event-Revision"] = client.get("/api/events/1", headers=headers).json()[
        "revision"
    ]
    headers["Idempotency-Key"] = "migration-test"
    path = f"/api/events/1/{action}"
    first = client.post(path, headers=headers, json={field: 2})
    assert first.status_code == status
    upgrade(engine, schema)
    retry = client.post(path, headers=headers, json={field: 2})
    assert retry.status_code == status
    assert retry.json() == first.json()
    with sessions() as session:
        assert session.get(Event, 1).seats_available == remaining


def test_upgrade_rejects_incompatible_table_without_partial_changes(legacy_api):
    _, _, engine, schema, _ = legacy_api

    with engine.begin() as conn:
        conn.execute(text(f'CREATE TABLE "{schema}".idempotency_results (key TEXT)'))
    with pytest.raises(RuntimeError, match="idempotency_results"):
        upgrade(engine, schema)
    columns = inspect(engine).get_columns("bookings", schema=schema)
    assert (
        next(c["type"].precision for c in columns if c["name"] == "total_price") == 18
    )


def test_upgrade_adds_ordered_page_indexes(legacy_api):
    _, _, engine, schema, _ = legacy_api
    upgrade(engine, schema)
    upgrade(engine, schema)
    indexes = {
        i["name"]: i["column_names"]
        for table in ["events", "bookings"]
        for i in inspect(engine).get_indexes(table, schema=schema)
    }
    assert indexes["ix_events_start_id"] == ["starts_at", "id"]
    assert indexes["ix_bookings_owner_date_id"] == ["user_id", "booked_at", "id"]
    assert indexes["ix_bookings_event_date_id"] == ["event_id", "booked_at", "id"]


def test_upgrade_adds_optional_image_storage(legacy_api):
    _, sessions, engine, schema, _ = legacy_api
    upgrade(engine, schema)
    upgrade(engine, schema)
    with sessions() as session:
        event = session.get(Event, 1)
        assert event.image_key is None and event.image_data is None


def test_existing_accounts_start_with_initial_session_version(legacy_api):
    _, sessions, engine, schema, _ = legacy_api
    upgrade(engine, schema)
    upgrade(engine, schema)
    with sessions() as session:
        assert session.get(User, 1).session_version == 0


def test_city_upgrade_keeps_existing_events_unassigned(legacy_api):
    _, sessions, engine, schema, _ = legacy_api
    upgrade(engine, schema)
    upgrade(engine, schema)
    with sessions() as session:
        assert session.get(Event, 1).city is None
    indexes = inspect(engine).get_indexes("events", schema=schema)
    assert "ix_events_city_start_id" in {index["name"] for index in indexes}


def test_repeated_upgrade_keeps_a_paid_checkout_and_legacy_bookings(legacy_api):
    client, _, engine, schema, headers = legacy_api
    upgrade(engine, schema)
    hold = client.post("/api/events/1/reserve", headers=headers, json={"tickets": 2})
    path = f"/api/checkout/{hold.json()['id']}"
    result = client.post(path + "/pay", headers=headers, json={"method": "wallet"})
    assert result.status_code == 200
    upgrade(engine, schema)
    assert client.get(path, headers=headers).json()["status"] == "paid"
    summary = client.get("/api/admin/events/1/summary", headers=headers).json()
    assert summary["paid_total"] == "39.90"
    assert summary["confirmed_booking_value"] == "79.80"


def test_upgrade_trusts_legacy_users_only_once(legacy_api):
    _, sessions, engine, schema, _ = legacy_api
    upgrade(engine, schema)
    with sessions.begin() as db:
        assert db.get(User, 1).email_verified_at is not None
        pending = User(email="pending@example.com", password_hash="unused", email_verified_at=None)
        db.add(pending)
        db.flush()
        pending_id = pending.id
    upgrade(engine, schema)
    with sessions() as db:
        assert db.get(User, pending_id).email_verified_at is None
