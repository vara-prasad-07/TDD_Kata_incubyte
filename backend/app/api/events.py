"""Authenticated event listing, search, and admin event creation."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin, get_current_user
from app.db.session import get_db
from app.schemas.event import EventCreate, EventResponse, EventSearch
from app.services.event import (
    EventCodeAlreadyExistsError,
    EventNotFoundError,
    create_event,
    get_upcoming_events,
    search_events,
    update_event,
)


router = APIRouter(prefix="/api/events", tags=["events"])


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
    details: EventCreate,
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
