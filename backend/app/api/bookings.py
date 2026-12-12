"""Authenticated booking history."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.booking import BookingResponse
from app.services.booking import get_user_bookings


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
    return get_user_bookings(session, user.id)
