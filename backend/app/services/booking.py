"""Booking queries and atomic booking and cancellation transactions."""

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Booking, BookingStatus, Event, User
from app.services.event import EventNotFoundError, get_event, require_revision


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


def get_user_bookings(session: Session, user_id: int) -> list[Booking]:
    statement = (
        select(Booking)
        .where(Booking.user_id == user_id)
        .order_by(Booking.booked_at.desc(), Booking.id.desc())
    )
    return list(session.scalars(statement))


def get_event_bookings(
    session: Session, event_id: int, *, page: int, page_size: int,
    booking_status: BookingStatus | None = None,
) -> tuple[list[Booking], int]:
    """Return one page and the filtered count for an existing event."""
    get_event(session, event_id)
    conditions = [Booking.event_id == event_id]
    if booking_status is not None:
        conditions.append(Booking.status == booking_status)
    total = session.scalar(select(func.count()).select_from(Booking).where(*conditions))
    statement = (
        select(Booking)
        .where(*conditions)
        .options(joinedload(Booking.user).load_only(User.id, User.email))
        .order_by(Booking.booked_at.desc(), Booking.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(session.scalars(statement)), total


def _commit_booking_changes(session: Session) -> None:
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise


def stage_booking(
    session: Session, event_id: int, user_id: int, tickets: int, revision: str | None,
) -> Booking:
    event = session.get(Event, event_id, with_for_update=True)
    if event is None:
        raise EventNotFoundError
    # Check time and inventory after acquiring the lock, including any lock wait.
    if event.starts_at <= datetime.now(timezone.utc):
        raise BookingConflictError("Event has already started.")
    require_revision(event, revision)
    if tickets > event.seats_available:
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
    if event.seats_available + booking.tickets > 2_147_483_647:
        raise BookingConflictError("Restored seats would exceed the supported limit.")

    booking.status = BookingStatus.CANCELLED
    event.seats_available += booking.tickets
    _commit_booking_changes(session)
    return booking
