"""Event queries and transactional writes."""

from datetime import datetime, timezone
from decimal import Decimal

from psycopg.errors import ForeignKeyViolation, RestrictViolation, UniqueViolation

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Booking, BookingStatus, Event
from app.schemas.event import EventCreate, EventSearch, EventUpdate


class EventCodeAlreadyExistsError(Exception):
    """An event already uses this event code."""


class EventNotFoundError(Exception):
    """The requested event does not exist."""


class MissingRevisionError(Exception):
    """The caller must first read the event details."""


class StaleRevisionError(Exception):
    """The event changed after the caller read it."""


class EventHasBookingsError(Exception):
    """Booking history prevents deleting this event."""


class SeatsLimitExceededError(Exception):
    """The resulting seat inventory would exceed PostgreSQL's integer limit."""


def require_revision(event: Event, revision: str | None) -> None:
    if not revision:
        raise MissingRevisionError
    if event.revision != revision:
        raise StaleRevisionError


def get_event(session: Session, event_id: int) -> Event:
    """Fetch an event regardless of start time or available seats."""
    event = session.get(Event, event_id)
    if event is None:
        raise EventNotFoundError
    return event


def get_event_summary(session: Session, event_id: int) -> dict[str, int | Decimal]:
    """Aggregate bookings and inventory in one database snapshot."""
    confirmed = Booking.status == BookingStatus.CONFIRMED
    cancelled = Booking.status == BookingStatus.CANCELLED
    statement = (
        select(
            Event.id.label("event_id"),
            Event.seats_available,
            func.coalesce(func.sum(Booking.tickets).filter(confirmed), 0)
            .label("confirmed_tickets"),
            func.coalesce(func.sum(Booking.tickets).filter(cancelled), 0)
            .label("cancelled_tickets"),
            func.coalesce(func.sum(Booking.total_price).filter(confirmed), Decimal("0.00"))
            .label("confirmed_booking_value"),
        )
        .outerjoin(Booking, Booking.event_id == Event.id)
        .where(Event.id == event_id)
        .group_by(Event.id, Event.seats_available)
    )
    summary = session.execute(statement).mappings().one_or_none()
    if summary is None:
        raise EventNotFoundError
    return dict(summary)


def get_upcoming_events(session: Session) -> list[Event]:
    statement = (
        select(Event)
        .where(Event.starts_at > datetime.now(timezone.utc))
        .order_by(Event.starts_at, Event.id)
    )
    return list(session.scalars(statement))


def search_events(session: Session, filters: EventSearch) -> list[Event]:
    statement = select(Event)
    if filters.name is not None:
        statement = statement.where(Event.name.icontains(filters.name, autoescape=True))
    if filters.venue is not None:
        statement = statement.where(Event.venue.icontains(filters.venue, autoescape=True))
    if filters.category is not None:
        statement = statement.where(func.lower(Event.category) == filters.category.lower())
    if filters.date_from is not None:
        statement = statement.where(Event.starts_at >= filters.date_from)
    if filters.date_to is not None:
        statement = statement.where(Event.starts_at <= filters.date_to)
    if filters.min_price is not None:
        statement = statement.where(Event.ticket_price >= filters.min_price)
    if filters.max_price is not None:
        statement = statement.where(Event.ticket_price <= filters.max_price)
    return list(session.scalars(statement.order_by(Event.starts_at, Event.id)))


def _commit_event_changes(session: Session) -> None:
    try:
        # The database unique constraint also protects concurrent requests.
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if (
            isinstance(error.orig, UniqueViolation)
            and error.orig.diag.constraint_name == "events_event_code_key"
        ):
            raise EventCodeAlreadyExistsError from None
        if (
            isinstance(error.orig, (ForeignKeyViolation, RestrictViolation))
            and error.orig.diag.constraint_name == "bookings_event_id_fkey"
        ):
            raise EventHasBookingsError from None
        raise


def create_event(session: Session, details: EventCreate) -> Event:
    event = Event(**details.model_dump())
    session.add(event)
    _commit_event_changes(session)
    return event


def _get_event_for_update(session: Session, event_id: int) -> Event:
    event = session.get(Event, event_id, with_for_update=True)
    if event is None:
        raise EventNotFoundError
    return event


def update_event(session: Session, event_id: int, details: EventUpdate, revision: str | None) -> Event:
    """Update event details without writing the available-seat inventory."""
    event = _get_event_for_update(session, event_id)
    require_revision(event, revision)
    for field, value in details.model_dump().items():
        setattr(event, field, value)
    _commit_event_changes(session)
    return event


def delete_event(session: Session, event_id: int) -> None:
    event = _get_event_for_update(session, event_id)
    session.delete(event)
    _commit_event_changes(session)


def stage_seat_addition(session: Session, event_id: int, seats: int) -> Event:
    event = _get_event_for_update(session, event_id)
    if event.seats_available + seats > 2_147_483_647:
        raise SeatsLimitExceededError
    event.seats_available += seats
    return event
