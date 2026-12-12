"""Event endpoints and admin authorization."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin
from app.db.session import get_db
from app.schemas.event import EventCreate, EventResponse
from app.services.event import EventCodeAlreadyExistsError, create_event


router = APIRouter(prefix="/api/events", tags=["events"])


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
