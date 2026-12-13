"""Authenticated event queries and admin event writes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin, get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.booking import BookingRequest, BookingResponse
from app.schemas.event import (
    AddSeatsRequest, EventCreate, EventResponse, EventSearch, EventUpdate,
)
from app.services.booking import BookingConflictError, create_booking
from app.services.event import (
    EventCodeAlreadyExistsError,
    EventHasBookingsError,
    EventNotFoundError,
    SeatsLimitExceededError,
    add_seats,
    create_event,
    delete_event,
    get_event,
    get_upcoming_events,
    search_events,
    update_event,
)


router = APIRouter(prefix="/api/events", tags=["events"])


@router.post(
    "/{id}/add-seats",
    response_model=EventResponse,
    dependencies=[Depends(get_current_admin)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Admin access required"},
        404: {"description": "Event not found"},
        409: {"description": "Available seats would exceed the supported limit"},
        503: {"description": "Authentication is not configured"},
    },
)
def increase_event_seats(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    details: AddSeatsRequest,
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return add_seats(session, event_id, details.seats)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None
    except SeatsLimitExceededError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Available seats would exceed the supported limit.",
        ) from None


@router.post(
    "/{id}/book",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"description": "Missing or invalid authentication token"},
        404: {"description": "Event not found"},
        409: {"description": "Event has started or not enough seats are available"},
        503: {"description": "Authentication is not configured"},
    },
)
def book_event(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    details: BookingRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return create_booking(session, event_id, user.id, details.tickets)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None
    except BookingConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from None


@router.get(
    "",
    response_model=list[EventResponse],
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        503: {"description": "Authentication is not configured"},
    },
)
def list_events(session: Annotated[Session, Depends(get_db)]):
    return get_upcoming_events(session)


@router.get(
    "/search",
    response_model=list[EventResponse],
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        503: {"description": "Authentication is not configured"},
    },
)
def find_events(
    filters: Annotated[EventSearch, Query()],
    session: Annotated[Session, Depends(get_db)],
):
    return search_events(session, filters)


@router.get(
    "/{id}",
    response_model=EventResponse,
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        404: {"description": "Event not found"},
        503: {"description": "Authentication is not configured"},
    },
)
def event_detail(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return get_event(session, event_id)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None


@router.post(
    "",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Admin access required"},
        409: {"description": "Event code already exists"},
        503: {"description": "Authentication is not configured"},
    },
)
def add_event(details: EventCreate, session: Annotated[Session, Depends(get_db)]):
    try:
        return create_event(session, details)
    except EventCodeAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Event code already exists."
        ) from None


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(get_current_admin)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Admin access required"},
        404: {"description": "Event not found"},
        409: {"description": "Event has bookings"},
        503: {"description": "Authentication is not configured"},
    },
)
def remove_event(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    session: Annotated[Session, Depends(get_db)],
):
    try:
        delete_event(session, event_id)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None
    except EventHasBookingsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete an event with bookings.",
        ) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/{id}",
    response_model=EventResponse,
    dependencies=[Depends(get_current_admin)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Admin access required"},
        404: {"description": "Event not found"},
        409: {"description": "Event code already exists"},
        503: {"description": "Authentication is not configured"},
    },
)
def edit_event(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    details: EventUpdate,
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return update_event(session, event_id, details)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None
    except EventCodeAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Event code already exists."
        ) from None
