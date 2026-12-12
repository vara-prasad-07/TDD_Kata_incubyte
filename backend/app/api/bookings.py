"""Authenticated booking history."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models import Booking, User
from app.schemas.booking import BookingResponse


router = APIRouter(prefix="/api/bookings", tags=["bookings"])


@router.get(
    "/me",
    response_model=list[BookingResponse],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        503: {"description": "Authentication is not configured"},
    },
)
def list_my_bookings(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    statement = (
        select(Booking)
        .where(Booking.user_id == user.id)
        .order_by(Booking.booked_at.desc(), Booking.id.desc())
    )
    return list(session.scalars(statement))
