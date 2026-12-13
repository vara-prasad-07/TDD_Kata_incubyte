"""Admin-only event booking queries."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_admin
from app.db.session import get_db
from app.models import Booking, BookingStatus, Event, User
from app.schemas.booking import EventBookingsPage


router = APIRouter(prefix="/api/admin/events", tags=["admin events"])


@router.get(
    "/{id}/bookings",
    response_model=EventBookingsPage,
    dependencies=[Depends(get_current_admin)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Admin access required"},
        404: {"description": "Event not found"},
        503: {"description": "Authentication is not configured"},
    },
)
def list_event_bookings(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    session: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1, le=2_147_483_647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    booking_status: Annotated[BookingStatus | None, Query(alias="status")] = None,
):
    if session.get(Event, event_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        )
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
    return {
        "items": list(session.scalars(statement)),
        "total": total, "page": page, "page_size": page_size,
    }
