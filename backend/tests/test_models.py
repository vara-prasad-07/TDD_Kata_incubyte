"""Verify model persistence and constraints against real PostgreSQL tables."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.db import Base
from app.db.connection import create_db_engine
from app.models import Booking, BookingStatus, Event, User


@pytest.fixture
def sessions():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")
    engine = create_db_engine(url)
    schema = f"test_models_{uuid4().hex}"
    try:
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        bound = engine.execution_options(schema_translate_map={None: schema})
        try:
            Base.metadata.create_all(bound)
            yield sessionmaker(bind=bound, expire_on_commit=False)
        finally:
            with engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        engine.dispose()


def make_event(**changes):
    values = dict(
        event_code="CONF-001", name="Python Conference", venue="City Hall",
        category="conference", starts_at=datetime.now(timezone.utc) + timedelta(days=1),
        ticket_price=Decimal("19.95"), seats_available=100,
    )
    return Event(**(values | changes))


def seed_booking(session):
    booking = Booking(
        user=User(email="guest@example.com", password_hash="already-hashed"),
        event=make_event(), tickets=2, total_price=Decimal("39.90"),
    )
    session.add(booking)
    session.flush()
    return booking


def test_booking_relationships_defaults_and_price_history(sessions):
    with sessions.begin() as session:
        booking = seed_booking(session)
        booking_id = booking.id
        assert booking.status is BookingStatus.CONFIRMED
        assert booking.user.is_admin is False
        assert booking.booked_at.tzinfo is not None
        assert booking.user.created_at.tzinfo is not None
        assert booking in booking.user.bookings
        assert booking in booking.event.bookings
        booking.event.ticket_price = Decimal("25.00")
    with sessions() as session:
        booking = session.get(Booking, booking_id)
        assert booking.total_price == Decimal("39.90")
        assert booking.event.ticket_price == Decimal("25.00")
        assert booking.event.starts_at.tzinfo is not None
        booking.status = BookingStatus.CANCELLED
        session.commit()
    with sessions() as session:
        assert session.get(Booking, booking_id).status is BookingStatus.CANCELLED


@pytest.mark.parametrize("field,value", [
    ("seats_available", -1), ("ticket_price", Decimal("-0.01")),
    ("name", "  "), ("venue", ""), ("category", ""), ("event_code", ""),
    ("starts_at", None), ("ticket_price", None),
])
def test_invalid_event_is_rejected(sessions, field, value):
    with sessions() as session:
        session.add(make_event(**{field: value}))
        with pytest.raises(IntegrityError):
            session.commit()


def test_free_sold_out_event_is_allowed(sessions):
    with sessions.begin() as session:
        session.add(make_event(ticket_price=Decimal("0.00"), seats_available=0))


def test_event_code_is_unique_on_insert_and_update(sessions):
    with sessions.begin() as session:
        session.add_all([make_event(), make_event(event_code="CONF-002")])
    with sessions() as session:
        session.add(make_event())
        with pytest.raises(IntegrityError):
            session.commit()
    with sessions() as session:
        other = session.scalar(select(Event).where(Event.event_code == "CONF-002"))
        other.event_code = "CONF-001"
        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.parametrize("email,password_hash", [
    ("", "hash"), ("  ", "hash"), ("a@example.com", ""),
    (None, "hash"), ("a@example.com", None),
])
def test_invalid_user_is_rejected(sessions, email, password_hash):
    with sessions() as session:
        session.add(User(email=email, password_hash=password_hash))
        with pytest.raises(IntegrityError):
            session.commit()


def test_user_email_is_unique(sessions):
    with sessions.begin() as session:
        session.add(User(email="guest@example.com", password_hash="hash"))
    with sessions() as session:
        session.add(User(email="guest@example.com", password_hash="hash"))
        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.parametrize("field,value", [
    ("tickets", 0), ("tickets", -1), ("tickets", None),
    ("total_price", Decimal("-0.01")), ("total_price", None),
    ("user_id", -1), ("event_id", -1),
])
def test_invalid_booking_is_rejected(sessions, field, value):
    with sessions.begin() as session:
        booking = seed_booking(session)
        values = dict(user_id=booking.user_id, event_id=booking.event_id,
                      tickets=1, total_price=Decimal("19.95"))
    with sessions() as session:
        with pytest.raises(IntegrityError):
            session.execute(insert(Booking).values(**(values | {field: value})))
            session.commit()


def test_status_constraint_also_protects_direct_sql(sessions):
    with sessions.begin() as session:
        booking_id = seed_booking(session).id
    with sessions() as session:
        # An untyped bind bypasses SQLAlchemy's enum validation.
        statement = Booking.__table__.update().where(Booking.id == booking_id)
        with pytest.raises(IntegrityError):
            session.execute(statement.values(status=text("'invalid'")))
            session.commit()


@pytest.mark.parametrize("parent", ["user", "event"])
def test_deleting_parent_preserves_booking_history(sessions, parent):
    with sessions.begin() as session:
        booking_id = seed_booking(session).id
    with sessions() as session:
        booking = session.get(Booking, booking_id)
        record = getattr(booking, parent)
        assert record.bookings  # Also exercise deletion with a loaded collection.
        session.delete(record)
        with pytest.raises(IntegrityError):
            session.commit()
    with sessions() as session:
        assert session.get(Booking, booking_id) is not None
