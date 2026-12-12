"""Atomic booking creation and seat inventory updates."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Booking, Event
from app.schemas.booking import BookingRequest
from app.services.event import EventNotFoundError


class BookingConflictError(Exception):
    """The event's current time or inventory prevents this booking."""


def create_booking(
    session: Session, event_id: int, user_id: int, details: BookingRequest,
) -> Booking:
    event = session.get(Event, event_id, with_for_update=True)
    if event is None:
        raise EventNotFoundError
    # Check time and inventory after acquiring the lock, including any lock wait.
    if event.starts_at <= datetime.now(timezone.utc):
        raise BookingConflictError("Event has already started.")
    if details.tickets > event.seats_available:
        raise BookingConflictError("Not enough seats available.")
    booking = Booking(
        user_id=user_id, event_id=event_id, tickets=details.tickets,
        total_price=event.ticket_price * details.tickets,
    )
    event.seats_available -= details.tickets
    session.add(booking)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise
    return booking
