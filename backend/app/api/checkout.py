"""Owner-only timed checkout. No banking credentials are accepted."""
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.events import EventRevision, IdempotencyKey
from app.db.session import get_db
from app.models import Booking, Event, Payment, Reservation, User
from app.schemas.booking import BookingRequest
from app.schemas.event import EventResponse
from app.services.event import EventNotFoundError, lock_event
from app.services.idempotency import IdempotencyConflictError, execute_inventory_change

router = APIRouter(prefix="/api", tags=["checkout"])
DB = Annotated[Session, Depends(get_db)]
Customer = Annotated[User, Depends(get_current_user)]
ID = Annotated[int, Path(gt=0, le=2147483647)]


class Hold(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tickets: int
    total_price: Decimal
    expires_at: datetime


class Checkout(Hold):
    event: EventResponse
    server_time: datetime
    status: Literal["active", "expired", "cancelled", "paid"]
    booking_id: int | None


class Pay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["upi", "card", "bank", "wallet"]
    decline: StrictBool = False


def locked_event(db, event_id):
    try:
        return lock_event(db, event_id)
    except EventNotFoundError:
        raise HTTPException(404, "Event not found.") from None


@router.post("/events/{event_id}/reserve", response_model=Hold, status_code=201)
def reserve(event_id: ID, details: BookingRequest, user: Customer, db: DB,
            key: IdempotencyKey = None, revision: EventRevision = None):
    def create():
        event = locked_event(db, event_id)
        now = db.scalar(select(func.clock_timestamp()))
        if event.cancelled_at or event.starts_at <= now:
            raise HTTPException(409, "Ticket sales are closed.")
        if revision and revision != event.revision:
            raise HTTPException(409, "Event changed. Review the updated details and price.")
        if details.tickets > event.available:
            raise HTTPException(409, "Not enough seats available.")
        hold = Reservation(
            event_id=event_id, user_id=user.id, tickets=details.tickets,
            total_price=event.ticket_price * details.tickets,
            expires_at=min(event.starts_at, now + timedelta(minutes=5)),
        )
        db.add(hold)
        return hold

    try:
        return execute_inventory_change(
            db, user_id=user.id, key=key,
            request=dict(action="reserve", event_id=event_id, tickets=details.tickets, revision=revision),
            change=create, response_model=Hold,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(409, str(exc)) from None


def load_checkout(db, user_id, hold_id, *, writing=False):
    owner = select(Reservation).where(Reservation.id == hold_id, Reservation.user_id == user_id)
    if writing:
        event_id = db.scalar(owner.with_only_columns(Reservation.event_id))
        if event_id is None:
            raise HTTPException(404, "Checkout not found.")
        locked_event(db, event_id)
    row = db.execute(owner.add_columns(Event, func.clock_timestamp()).join(Event)).one_or_none()
    if row is None:
        raise HTTPException(404, "Checkout not found.")
    hold, event, now = row
    if hold.booking_id:
        state = "paid"
    elif hold.cancelled or event.cancelled_at:
        state = "cancelled"
    elif now >= hold.expires_at or now >= event.starts_at:
        state = "expired"
    else:
        state = "active"
    return hold, event, state, now


def snapshot(hold, event, state, now):
    return Checkout(**Hold.model_validate(hold).model_dump(), event=event,
                    booking_id=hold.booking_id, status=state, server_time=now)


@router.get("/checkout/{hold_id}", response_model=Checkout)
def checkout(hold_id: ID, user: Customer, db: DB):
    return snapshot(*load_checkout(db, user.id, hold_id))


@router.post("/checkout/{hold_id}/cancel")
def release(hold_id: ID, user: Customer, db: DB):
    hold, _, state, _ = load_checkout(db, user.id, hold_id, writing=True)
    if state == "paid":
        raise HTTPException(409, "Payment was completed. Check My bookings.")
    if state == "active":
        hold.cancelled = True
        db.commit()
    return {"status": "cancelled"}


@router.post("/checkout/{hold_id}/pay")
def pay(hold_id: ID, details: Pay, user: Customer, db: DB):
    hold, event, state, _ = load_checkout(db, user.id, hold_id, writing=True)
    if state == "paid":
        return {"booking_id": hold.booking_id}
    if state != "active":
        raise HTTPException(409, f"Checkout {state}.")
    if details.decline:
        raise HTTPException(402, "Simulated payment declined. Try another method.")
    booking = Booking(
        user_id=user.id, event_id=event.id, tickets=hold.tickets, total_price=hold.total_price,
        payment=Payment(amount=hold.total_price, method=details.method),
    )
    event.seats_available -= hold.tickets
    db.add(booking)
    db.flush()
    hold.booking_id = booking.id
    db.commit()
    return {"booking_id": booking.id}
