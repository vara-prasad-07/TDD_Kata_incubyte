"""Booking input, persisted booking responses, and confirmation event details."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from app.schemas.page import Page, PageRequest

from pydantic import BaseModel, ConfigDict, Field

from app.models import BookingStatus
from app.schemas.event import EventResponse


class BookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tickets: int = Field(strict=True, ge=1, le=2_147_483_647)


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    event_id: int
    tickets: int
    total_price: Decimal
    booked_at: datetime
    status: BookingStatus


class BookingDetailResponse(BookingResponse):
    event: EventResponse


class BookingCustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str


class AdminBookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    tickets: int
    total_price: Decimal
    booked_at: datetime
    status: BookingStatus
    customer: BookingCustomerResponse = Field(validation_alias="user")


class EventBookingsPage(BaseModel):
    items: list[AdminBookingResponse]
    total: int
    page: int
    page_size: int

class HistoryRequest(PageRequest):
    group: Literal["upcoming", "past", "cancelled"] | None = None


class HistoryPage(Page):
    items: list[BookingDetailResponse]
    counts: dict[str, int]
