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
    cancelled_by_event: bool = Field(default=False, exclude_if=lambda value: not value)


class PaymentReceipt(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    reference: str
    method: str
    amount: Decimal
    status: str
    paid_at: datetime
    refunded_at: datetime | None


class BookingDetailResponse(BookingResponse):
    payment: PaymentReceipt | None = Field(default=None, exclude_if=lambda p: p is None)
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
    cancelled_by_event: bool = Field(default=False, exclude_if=lambda value: not value)
    payment: PaymentReceipt | None = Field(default=None, exclude_if=lambda p: p is None)
    customer: BookingCustomerResponse = Field(validation_alias="user")


class EventBookingsPage(Page):
    items: list[AdminBookingResponse]


class HistoryRequest(PageRequest):
    group: Literal["upcoming", "past", "cancelled"] | None = None


class HistoryPage(Page):
    items: list[BookingDetailResponse]
    affected_bookings: int = Field(default=0, exclude_if=lambda value: not value)
    counts: dict[str, int]
