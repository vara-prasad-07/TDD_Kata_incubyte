"""Authenticated booking history, owner-only confirmations and cancellation."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.booking import BookingDetailResponse, BookingResponse, HistoryPage, HistoryRequest
from app.services.booking import (
    BookingConflictError,
    BookingNotFoundError,
    BookingOwnershipError,
    cancel_booking,
    get_owned_booking,
    get_user_bookings,
)


router = APIRouter(prefix="/api/bookings", tags=["bookings"])


@router.get(
    "/me",
    response_model=HistoryPage | list[BookingResponse],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        503: {"description": "Authentication is not configured"},
    },
)
def list_my_bookings(
    filters: Annotated[HistoryRequest, Query()],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    return get_user_bookings(session, user.id, filters)


@router.get(
    "/{id}",
    response_model=BookingDetailResponse,
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Only the booking owner can view this booking"},
        404: {"description": "Booking not found"},
        503: {"description": "Authentication is not configured"},
    },
)
def booking_detail(
    booking_id: Annotated[int, Path(alias="id", gt=0)],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return get_owned_booking(session, booking_id, user.id)
    except BookingNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found."
        ) from None
    except BookingOwnershipError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the booking owner can view this booking.",
        ) from None


@router.post(
    "/{id}/cancel",
    response_model=BookingResponse,
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Only the booking owner can cancel"},
        404: {"description": "Booking not found"},
        409: {"description": "Already cancelled, event started, or restored seats exceed limit"},
        503: {"description": "Authentication is not configured"},
    },
)
def cancel_own_booking(
    booking_id: Annotated[int, Path(alias="id", gt=0)],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return cancel_booking(session, booking_id, user.id)
    except BookingNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found."
        ) from None
    except BookingOwnershipError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only the booking owner can cancel."
        ) from None
    except BookingConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from None
