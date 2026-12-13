"""Admin-only event booking queries."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin
from app.db.session import get_db
from app.models import BookingStatus
from app.schemas.booking import EventBookingsPage
from app.schemas.event import DashboardResponse, EventSummaryResponse
from app.services.booking import get_event_bookings
from app.services.event import EventNotFoundError, dashboard, get_event_summary


router = APIRouter(prefix="/api/admin/events", tags=["admin events"])


@router.get("/dashboard", response_model=DashboardResponse, dependencies=[Depends(get_current_admin)])
def event_dashboard(session: Annotated[Session, Depends(get_db)]):
    return dashboard(session)


@router.get(
    "/{id}/summary",
    response_model=EventSummaryResponse,
    dependencies=[Depends(get_current_admin)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Admin access required"},
        404: {"description": "Event not found"},
        503: {"description": "Authentication is not configured"},
    },
)
def event_summary(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return get_event_summary(session, event_id)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None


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
    try:
        items, total = get_event_bookings(
            session, event_id, page=page, page_size=page_size, booking_status=booking_status,
        )
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None
    return {
        "items": items,
        "total": total, "page": page, "page_size": page_size,
    }
