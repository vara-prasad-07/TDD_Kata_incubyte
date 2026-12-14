"""Event queries and transactional writes."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from psycopg.errors import ForeignKeyViolation, RestrictViolation, UniqueViolation

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Booking, BookingStatus, Event, Payment, Reservation
from app.models.checkout import held_seats
from app.schemas.event import EventCreate, EventList, EventSearch, EventUpdate
from app.schemas.page import DEFAULT_PAGE_SIZE
from app.services.page import read_page


MAX_EVENT_CAPACITY = 2_147_483_647


class EventCodeAlreadyExistsError(Exception):
    """An event already uses this event code."""


class EventNotFoundError(Exception):
    """The requested event does not exist."""


class StaleRevisionError(Exception):
    """The event changed after the caller read it."""


class EventCancelledError(Exception):
    """Cancelled events cannot be changed or reopened."""


class ActiveCheckoutError(Exception):
    """A buyer is reviewing this event."""


class EventStartedError(Exception):
    """Only upcoming events can be cancelled."""


class EventHasBookingsError(Exception):
    """Booking history prevents deleting this event."""


class SeatsLimitExceededError(Exception):
    """The resulting seat inventory would exceed PostgreSQL's integer limit."""


def check_revision(event: Event, revision: str | None) -> None:
    if revision is not None and event.revision != revision:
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
            (Event.seats_available - Event.held).label("seats_available"),
            Event.held.label("held_tickets"),
            func.sum(Payment.amount).filter(Payment.status == "paid").label("paid_total"),
            func.sum(Payment.amount).filter(Payment.status == "refunded").label("refunded_total"),
            func.coalesce(func.sum(Booking.tickets).filter(confirmed), 0)
            .label("confirmed_tickets"),
            func.coalesce(func.sum(Booking.tickets).filter(cancelled), 0)
            .label("cancelled_tickets"),
            func.coalesce(func.sum(Booking.total_price).filter(confirmed), Decimal("0.00"))
            .label("confirmed_booking_value"),
        )
        .outerjoin(Booking, Booking.event_id == Event.id)
        .outerjoin(Payment, Payment.booking_id == Booking.id)
        .where(Event.id == event_id)
        .group_by(Event.id, Event.seats_available)
    )
    summary = session.execute(statement).mappings().one_or_none()
    if summary is None:
        raise EventNotFoundError
    return dict(summary)


def _event_order(row):
    return row.starts_at, row.id


def _event_page(session, statement, filters):
    def order(row):
        if filters.sort == "low":
            return row.ticket_price, row.id
        if filters.sort == "high":
            return row.ticket_price.desc(), row.id
        return _event_order(row)

    if not filters.paged:
        return list(
            session.scalars(statement.order_by(*order(Event)).limit(DEFAULT_PAGE_SIZE))
        )
    page, size = filters.bounds
    summary = statement.with_only_columns(
        func.count().label("total"), maintain_column_froms=True
    )
    items, stats = read_page(session, Event, statement, summary, order, page, size)
    return dict(items=items, page=page, page_size=size, **stats)


def _in_city(query, city: str | None):
    if city:
        return query.where(func.lower(Event.city) == city.lower())
    return query


def upcoming_cities(session: Session):
    query = (
        select(Event.city)
        .where(Event.city.is_not(None), Event.cancelled_at.is_(None), Event.starts_at > datetime.now(timezone.utc))
        .distinct()
        .order_by(Event.city)
    )
    return list(session.scalars(query))


def get_upcoming_events(session: Session, filters: EventList):
    statement = select(Event).where(Event.cancelled_at.is_(None), Event.starts_at > datetime.now(timezone.utc))
    return _event_page(session, _in_city(statement, filters.city), filters)


def event_categories(session: Session, include_past: bool, city: str | None):
    query = select(Event.category).distinct().order_by(Event.category)
    if not include_past:
        query = query.where(Event.cancelled_at.is_(None), Event.starts_at > datetime.now(timezone.utc))
    return list(session.scalars(_in_city(query, city)))


def get_event_image(session: Session, event_id: int, key: str) -> bytes | None:
    return session.scalar(
        select(Event.image_data).where(Event.id == event_id, Event.image_key == key)
    )


def dashboard(session: Session):
    now = datetime.now(timezone.utc)
    upcoming = Event.cancelled_at.is_(None) & (Event.starts_at > now)
    summary = select(
        func.count().label("upcoming"),
        func.count().filter(Event.starts_at <= now + timedelta(days=7)).label("week"),
        func.coalesce(func.sum(Event.seats_available - Event.held), 0).label("available"),
        func.count().filter(Event.seats_available == Event.held).label("sold"),
    ).where(upcoming)
    items, stats = read_page(
        session, Event, select(Event).where(upcoming), summary, _event_order, 1, 5
    )
    return dict(items=items, **stats)


def search_events(session: Session, filters: EventSearch):
    statement = select(Event)
    now = datetime.now(timezone.utc)
    if filters.status == "cancelled":
        statement = statement.where(Event.cancelled_at.is_not(None))
    elif filters.status != "all":
        statement = statement.where(Event.cancelled_at.is_(None))
    if filters.status == "past":
        statement = statement.where(Event.starts_at <= now)
    elif filters.status not in ("all", "cancelled"):
        statement = statement.where(Event.starts_at > now)
        if filters.status == "week":
            statement = statement.where(Event.starts_at <= now + timedelta(days=7))
        if filters.status == "available":
            statement = statement.where(Event.seats_available > Event.held)
        if filters.status == "sold":
            statement = statement.where(Event.seats_available == Event.held)
    if filters.q:
        fields = func.concat_ws(
            " ", Event.name, Event.event_code, Event.category, Event.venue, Event.city
        )
        statement = statement.where(fields.icontains(filters.q, autoescape=True))
    if filters.name is not None:
        statement = statement.where(Event.name.icontains(filters.name, autoescape=True))
    if filters.venue is not None:
        statement = statement.where(
            Event.venue.icontains(filters.venue, autoescape=True)
        )
    if filters.category is not None:
        statement = statement.where(
            func.lower(Event.category) == filters.category.lower()
        )
    if filters.date_from is not None:
        statement = statement.where(Event.starts_at >= filters.date_from)
    if filters.date_to is not None:
        statement = statement.where(Event.starts_at <= filters.date_to)
    if filters.min_price is not None:
        statement = statement.where(Event.ticket_price >= filters.min_price)
    if filters.max_price is not None:
        statement = statement.where(Event.ticket_price <= filters.max_price)
    return _event_page(session, _in_city(statement, filters.city), filters)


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


def _apply_photo(event: Event, details: EventCreate | EventUpdate) -> None:
    if "image" in details.model_fields_set:
        event.image_data = details.image
        event.image_key = uuid4().hex if details.image else None


def create_event(session: Session, details: EventCreate) -> Event:
    event = Event(**details.model_dump(exclude={"image"}))
    _apply_photo(event, details)
    session.add(event)
    _commit_event_changes(session)
    return event


def lock_event(session: Session, event_id: int) -> Event:
    event = session.get(Event, event_id, with_for_update=True)
    if event is None:
        raise EventNotFoundError
    # A waiting FOR UPDATE query can have a snapshot older than the previous
    # writer's commit. Read holds again only after acquiring the event lock.
    event.held = session.scalar(select(held_seats(event_id)))
    return event


def update_event(session: Session, event_id: int, details: EventUpdate, revision: str | None) -> Event:
    """Update event details without writing the available-seat inventory."""
    event = lock_event(session, event_id)
    if event.cancelled_at is not None:
        raise EventCancelledError
    if event.held:
        raise ActiveCheckoutError
    check_revision(event, revision)
    for field, value in details.model_dump(exclude={"image"}, exclude_unset=True).items():
        setattr(event, field, value)
    _apply_photo(event, details)
    _commit_event_changes(session)
    return event


def cancel_event(session: Session, event_id: int) -> Event:
    """Serialize with ticket sales and individual cancellations on the event row."""
    event = lock_event(session, event_id)
    if event.cancelled_at is not None:
        return event
    now = datetime.now(timezone.utc)
    if event.starts_at <= now:
        raise EventStartedError
    session.execute(
        update(Reservation).where(
            Reservation.event_id == event_id, Reservation.booking_id.is_(None),
            ~Reservation.cancelled, Reservation.expires_at > now,
        ).values(cancelled=True)
    )
    session.execute(
        update(Payment).where(
            Payment.booking_id.in_(select(Booking.id).where(Booking.event_id == event_id)),
            Payment.status == "paid",
        ).values(status="refunded", refunded_at=now)
    )
    event.cancelled_at = now
    event.seats_available = 0
    session.execute(
        update(Booking)
        .where(Booking.event_id == event_id, Booking.status == BookingStatus.CONFIRMED)
        .values(status=BookingStatus.CANCELLED, cancelled_by_event=True)
        .execution_options(synchronize_session=False)
    )
    _commit_event_changes(session)
    return event


def delete_event(session: Session, event_id: int) -> None:
    event = lock_event(session, event_id)
    if event.held:
        raise ActiveCheckoutError
    session.delete(event)
    _commit_event_changes(session)


def stage_seat_addition(session: Session, event_id: int, seats: int) -> Event:
    event = lock_event(session, event_id)
    if event.cancelled_at is not None:
        raise EventCancelledError
    # Inventory writers lock this event first, so the sum includes any booking
    # or cancellation that committed while we waited for the lock.
    confirmed = session.scalar(
        select(func.coalesce(func.sum(Booking.tickets), 0)).where(
            Booking.event_id == event_id,
            Booking.status == BookingStatus.CONFIRMED,
        )
    )
    if event.seats_available + confirmed + seats > MAX_EVENT_CAPACITY:
        raise SeatsLimitExceededError
    event.seats_available += seats
    return event
