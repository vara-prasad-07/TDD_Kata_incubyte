"""Authenticated event queries and admin event writes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin, get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.booking import BookingRequest, BookingResponse
from app.schemas.event import (
    City, AddSeatsRequest, EventCreate, EventDetailResponse, EventList, EventPage, EventResponse, EventSearch, EventUpdate,
)
from app.services.booking import BookingConflictError, stage_booking
from app.services.event import (
    ActiveCheckoutError,
    EventCodeAlreadyExistsError,
    EventHasBookingsError,
    EventCancelledError,
    EventStartedError,
    cancel_event,
    EventNotFoundError,
    SeatsLimitExceededError,
    StaleRevisionError,
    create_event,
    delete_event,
    get_event,
    get_upcoming_events,
    search_events,
    stage_seat_addition,
    event_categories,
    upcoming_cities,
    get_event_image,
    update_event,
)
from app.services.idempotency import IdempotencyConflictError, execute_inventory_change


EventRevision = Annotated[
    str | None,
    Header(
        alias="Event-Revision",
        min_length=1,
        pattern=r"^\S+$",
        max_length=64,
        description="Optional. Send the revision from the event detail GET to reject stale writes.",
    ),
]
IdempotencyKey = Annotated[
    str | None, Header(alias="Idempotency-Key", max_length=255, pattern=r"^[!-~]+$")
]

router = APIRouter(prefix="/api/events", tags=["events"])


@router.post(
    "/{id}/add-seats",
    response_model=EventResponse,
    responses={
        401: {"description": "Missing or invalid authentication token"},
        403: {"description": "Admin access required"},
        404: {"description": "Event not found"},
        409: {"description": "Seat limit exceeded or conflicting Idempotency-Key"},
        503: {"description": "Authentication is not configured"},
    },
)
def increase_event_seats(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    details: AddSeatsRequest,
    admin: Annotated[User, Depends(get_current_admin)],
    session: Annotated[Session, Depends(get_db)],
    key: IdempotencyKey = None,
):
    try:
        return execute_inventory_change(
            session,
            user_id=admin.id,
            key=key,
            request={"action": "add-seats", "event_id": event_id, **details.model_dump()},
            change=lambda: stage_seat_addition(session, event_id, details.seats),
            response_model=EventResponse,
        )
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None
    except IdempotencyConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except EventCancelledError:
        raise HTTPException(409, "Event has been cancelled.") from None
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
        409: {"description": "Event changed, started, insufficient seats or conflicting Idempotency-Key"},
        503: {"description": "Authentication is not configured"},
    },
)
def book_event(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    details: BookingRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
    key: IdempotencyKey = None,
    revision: EventRevision = None,
):
    try:
        # Keep the old fingerprint for replays of bookings made before revisions.
        request = {"action": "book", "event_id": event_id, **details.model_dump()}
        if revision is not None:
            request["revision"] = revision
        return execute_inventory_change(
            session,
            user_id=user.id,
            key=key,
            request=request,
            change=lambda: stage_booking(session, event_id, user.id, details.tickets, revision),
            response_model=BookingResponse,
        )
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None
    except StaleRevisionError:
        raise HTTPException(409, "Event changed. Review the updated details and price before confirming again.") from None
    except (BookingConflictError, IdempotencyConflictError) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from None


@router.get(
    "",
    response_model=EventPage | list[EventResponse],
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"description": "Missing or invalid authentication token"},
        503: {"description": "Authentication is not configured"},
    },
)
def list_events(
    filters: Annotated[EventList, Query()],
    session: Annotated[Session, Depends(get_db)],
):
    return get_upcoming_events(session, filters)


@router.get("/categories", response_model=list[str], dependencies=[Depends(get_current_user)])
def list_categories(
    session: Annotated[Session, Depends(get_db)],
    include_past: bool = False,
    city: City | None = None,
):
    return event_categories(session, include_past, city)


@router.get("/cities", response_model=list[str], dependencies=[Depends(get_current_user)])
def list_cities(session: Annotated[Session, Depends(get_db)]):
    return upcoming_cities(session)


@router.get("/{id}/image/{key}", response_class=Response)
def event_photo(
    event_id: Annotated[int, Path(alias="id", gt=0, le=2_147_483_647)],
    key: str,
    session: Annotated[Session, Depends(get_db)],
):
    """Anyone with the opaque photo link can view the current image."""
    data = get_event_image(session, event_id, key)
    if data is None:
        raise HTTPException(404, "Photo not found.")
    return Response(data, media_type="image/webp", headers={"Cache-Control": "private, no-cache"})


@router.get(
    "/search",
    response_model=EventPage | list[EventResponse],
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
    response_model=EventDetailResponse,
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


@router.post(
    "/{id}/cancel",
    response_model=EventDetailResponse,
    dependencies=[Depends(get_current_admin)],
    responses={404: {"description": "Event not found"}, 409: {"description": "Event started"}},
)
def cancel_upcoming_event(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    session: Annotated[Session, Depends(get_db)],
):
    try:
        return cancel_event(session, event_id)
    except EventNotFoundError:
        raise HTTPException(404, "Event not found.") from None
    except EventStartedError:
        raise HTTPException(409, "Event has already started.") from None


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
    except ActiveCheckoutError:
        raise HTTPException(409, "Tickets are held at checkout. Try again later.") from None
    except EventHasBookingsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Booking history prevents deletion. Use Cancel event for an active upcoming event.",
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
        412: {"description": "Event details changed"},
        503: {"description": "Authentication is not configured"},
    },
)
def edit_event(
    event_id: Annotated[int, Path(alias="id", gt=0)],
    details: EventUpdate,
    session: Annotated[Session, Depends(get_db)],
    revision: EventRevision = None,
):
    try:
        return update_event(session, event_id, details, revision)
    except ActiveCheckoutError:
        raise HTTPException(409, "Tickets are held at checkout. Try again later.") from None
    except EventCancelledError:
        raise HTTPException(409, "Event has been cancelled.") from None
    except StaleRevisionError:
        raise HTTPException(412, "Event changed. Copy any edits you want to keep before reloading.") from None
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
        ) from None
    except EventCodeAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Event code already exists."
        ) from None
