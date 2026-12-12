"""Transactional event writes."""

from psycopg.errors import UniqueViolation

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Event
from app.schemas.event import EventCreate


class EventCodeAlreadyExistsError(Exception):
    """An event already uses this event code."""


def create_event(session: Session, details: EventCreate) -> Event:
    event = Event(**details.model_dump())
    session.add(event)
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
        raise
    return event
