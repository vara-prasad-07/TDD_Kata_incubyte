"""Booking history; seat updates and status transitions belong in transactions."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import Index, CheckConstraint, DateTime, Enum as SqlEnum, ForeignKey, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from .checkout import Payment

if TYPE_CHECKING:
    from .event import Event
    from .user import User


class BookingStatus(str, Enum):
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        Index("ix_bookings_owner_date_id", "user_id", "booked_at", "id"),
        Index("ix_bookings_event_date_id", "event_id", "booked_at", "id"),
        CheckConstraint("tickets >= 1", name="ck_bookings_tickets_positive"),
        CheckConstraint("total_price >= 0", name="ck_bookings_total_price_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="RESTRICT"), index=True
    )
    tickets: Mapped[int] = mapped_column()
    # Persist the total calculated from the ticket price at booking time.
    total_price: Mapped[Decimal] = mapped_column(Numeric(22, 2))
    booked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    cancelled_by_event: Mapped[bool] = mapped_column(server_default="false")
    status: Mapped[BookingStatus] = mapped_column(
        SqlEnum(
            BookingStatus,
            values_callable=lambda enum: [item.value for item in enum],
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            name="ck_bookings_status",
        ),
        default=BookingStatus.CONFIRMED,
        server_default=BookingStatus.CONFIRMED.value,
    )

    payment: Mapped[Payment | None] = relationship(lazy="selectin")
    user: Mapped[User] = relationship(back_populates="bookings")
    event: Mapped[Event] = relationship(back_populates="bookings")
