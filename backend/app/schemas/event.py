"""Event inputs, shared event responses, and admin summary output."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal

from app.schemas.image import event_image
from app.schemas.page import Page, PageRequest

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class EventDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event_code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    venue: str = Field(min_length=1, max_length=255)
    category: str = Field(min_length=1, max_length=50)
    starts_at: AwareDatetime
    ticket_price: Decimal = Field(
        ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    city: City | None = None
    image: bytes | None = None

    _validate_image = field_validator(
        "image", mode="before", json_schema_input_type=str | None
    )(event_image)

    @field_validator("starts_at")
    @classmethod
    def future_start(cls, value: datetime) -> datetime:
        if value <= datetime.now(timezone.utc):
            raise ValueError("Start date and time must be in the future.")
        return value


class EventCreate(EventDetails):
    seats_available: int = Field(strict=True, ge=0, le=2_147_483_647)


class EventUpdate(EventDetails):
    """Replace event details while inventory uses separate operations."""


class AddSeatsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seats: int = Field(strict=True, ge=1, le=2_147_483_647)


class EventList(PageRequest):
    city: City | None = None
    sort: Literal["date", "low", "high"] = "date"


class EventSearch(EventList):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: Literal["all","upcoming","week","sold","available","past","cancelled"] = "all"
    q: str | None = Field(default=None,max_length=255)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    venue: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, min_length=1, max_length=50)
    date_from: AwareDatetime | None = None
    date_to: AwareDatetime | None = None
    min_price: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_price: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_ranges(self):
        if (
            self.date_from is not None and self.date_to is not None
            and self.date_from > self.date_to
        ):
            raise ValueError("date_from must be on or before date_to.")
        if (
            self.min_price is not None and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price must be less than or equal to max_price.")
        return self


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    event_code: str
    name: str
    venue: str
    category: str
    starts_at: datetime
    ticket_price: Decimal
    seats_available: int = Field(validation_alias="available")
    city: str | None = Field(default=None, exclude_if=lambda value: value is None)
    cancelled_at: datetime | None = Field(default=None, exclude_if=lambda value: value is None)
    image_url: str | None = Field(default=None, exclude_if=lambda value: value is None)


class EventDetailResponse(EventResponse):
    revision: str = Field(description="Optional concurrency check. Send as Event-Revision when booking or editing.")


class EventSummaryResponse(BaseModel):
    event_id: int
    confirmed_tickets: int
    cancelled_tickets: int
    seats_available: int
    confirmed_booking_value: Decimal
    held_tickets: int = Field(default=0, exclude_if=lambda n: not n)
    paid_total: Decimal | None = Field(default=None, exclude_if=lambda n: n is None)
    refunded_total: Decimal | None = Field(default=None, exclude_if=lambda n: n is None)

class EventPage(Page):
    items: list[EventResponse]


class DashboardResponse(BaseModel):
    items: list[EventResponse]
    upcoming: int
    week: int
    available: int
    sold: int
