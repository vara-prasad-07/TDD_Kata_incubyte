"""User booking history and atomic booking creation."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Booking, Event
from app.services.event import EventNotFoundError


class BookingConflictError(Exception):
    """The event's current time or inventory prevents this booking."""


def get_user_bookings(session: Session, user_id: int) -> list[Booking]:
    statement = (
        select(Booking)
        .where(Booking.user_id == user_id)
        .order_by(Booking.booked_at.desc(), Booking.id.desc())
    )
    return list(session.scalars(statement))


def create_booking(
    session: Session, event_id: int, user_id: int, tickets: int,
) -> Booking:
    event = session.get(Event, event_id, with_for_update=True)
    if event is None:
        raise EventNotFoundError
    # Check time and inventory after acquiring the lock, including any lock wait.
    if event.starts_at <= datetime.now(timezone.utc):
        raise BookingConflictError("Event has already started.")
    if tickets > event.seats_available:
        raise BookingConflictError("Not enough seats available.")
    booking = Booking(
        user_id=user_id, event_id=event_id, tickets=tickets,
        total_price=event.ticket_price * tickets,
    )
    event.seats_available -= tickets
    session.add(booking)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise
    return booking
