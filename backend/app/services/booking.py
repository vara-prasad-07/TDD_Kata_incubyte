"""Booking queries and atomic booking and cancellation transactions."""

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Booking, BookingStatus, Event, User
from app.schemas.booking import HistoryRequest
from app.schemas.page import DEFAULT_PAGE_SIZE
from app.services.page import read_page
from app.services.event import MAX_EVENT_CAPACITY, EventNotFoundError, check_revision, lock_event


class BookingConflictError(Exception):
    """A booking operation conflicts with its current state or inventory."""


class BookingNotFoundError(Exception):
    """The requested booking does not exist."""


class BookingOwnershipError(Exception):
    """The requested booking belongs to another user."""


def get_owned_booking(session: Session, booking_id: int, user_id: int) -> Booking:
    """Read current ownership from the database for each request."""
    booking = session.get(Booking, booking_id)
    if booking is None:
        raise BookingNotFoundError
    if booking.user_id != user_id:
        raise BookingOwnershipError
    return booking


def _booking_order(row):
    return row.booked_at.desc(), row.id.desc()


def get_user_bookings(session: Session, user_id: int, filters: HistoryRequest):
    owner = Booking.user_id == user_id
    statement = select(Booking).where(owner)
    if not filters.paged and not filters.group:
        return list(
            session.scalars(
                statement.order_by(*_booking_order(Booking)).limit(DEFAULT_PAGE_SIZE)
            )
        )
    now = datetime.now(timezone.utc)
    confirmed = Booking.status == BookingStatus.CONFIRMED
    groups = {
        "upcoming": confirmed & (Event.starts_at > now),
        "past": confirmed & (Event.starts_at <= now),
        "cancelled": Booking.status == BookingStatus.CANCELLED,
    }
    summary = (
        select(
            func.count().filter(Booking.cancelled_by_event, Event.starts_at > now).label("affected"),
            *(
                func.count().filter(condition).label(name)
                for name, condition in groups.items()
            )
        )
        .select_from(Booking)
        .join(Event)
        .where(owner)
    )
    if filters.group:
        statement = statement.join(Event).where(groups[filters.group])
    page, size = filters.bounds
    items, counts = read_page(
        session,
        Booking,
        statement,
        summary,
        _booking_order,
        page,
        size,
        eager=lambda row: (joinedload(row.event), joinedload(row.payment)),
    )
    affected = counts.pop("affected")
    total = counts[filters.group] if filters.group else sum(counts.values())
    return dict(items=items, affected_bookings=affected, counts=counts, total=total, page=page, page_size=size)


def get_event_bookings(
    session: Session,
    event_id: int,
    *,
    page: int,
    page_size: int,
    booking_status: BookingStatus | None = None,
) -> tuple[list[Booking], int]:
    """Return one page and the filtered count for an existing event."""
    conditions = [Booking.event_id == event_id]
    if booking_status is not None:
        conditions.append(Booking.status == booking_status)
    count = (
        select(func.count()).select_from(Booking).where(*conditions).scalar_subquery()
    )
    summary = (
        select(count.label("total")).select_from(Event).where(Event.id == event_id)
    )
    result = read_page(
        session,
        Booking,
        select(Booking).where(*conditions),
        summary,
        _booking_order,
        page,
        page_size,
        eager=lambda row: (joinedload(row.user).load_only(User.id, User.email), joinedload(row.payment)),
    )
    if result is None:
        raise EventNotFoundError
    items, stats = result
    return items, stats["total"]


def _commit_booking_changes(session: Session) -> None:
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise


def stage_booking(
    session: Session, event_id: int, user_id: int, tickets: int, revision: str | None,
) -> Booking:
    event = lock_event(session, event_id)
    if event.cancelled_at is not None:
        raise BookingConflictError("Event has been cancelled.")
    # Check time and inventory after acquiring the lock, including any lock wait.
    if event.starts_at <= datetime.now(timezone.utc):
        raise BookingConflictError("Event has already started.")
    check_revision(event, revision)
    if tickets > event.available:
        raise BookingConflictError("Not enough seats available.")
    booking = Booking(
        user_id=user_id, event_id=event_id, tickets=tickets,
        total_price=event.ticket_price * tickets,
    )
    event.seats_available -= tickets
    session.add(booking)
    return booking


def cancel_booking(session: Session, booking_id: int, user_id: int) -> Booking:
    booking = get_owned_booking(session, booking_id, user_id)

    # Inventory writers lock the event first. Reload booking state after waiting
    # so simultaneous cancellations cannot both return its tickets.
    event = session.get(Event, booking.event_id, with_for_update=True)
    if event is None:
        raise BookingNotFoundError
    session.refresh(booking, with_for_update=True)
    if booking.status == BookingStatus.CANCELLED:
        raise BookingConflictError("Booking is already cancelled.")
    if event.starts_at <= datetime.now(timezone.utc):
        raise BookingConflictError("Event has already started.")
    if event.seats_available + booking.tickets > MAX_EVENT_CAPACITY:
        raise BookingConflictError("Restored seats would exceed the supported limit.")

    if booking.payment and booking.payment.status == "paid":
        booking.payment.status = "refunded"
        booking.payment.refunded_at = datetime.now(timezone.utc)
    booking.status = BookingStatus.CANCELLED
    event.seats_available += booking.tickets
    _commit_booking_changes(session)
    return booking
