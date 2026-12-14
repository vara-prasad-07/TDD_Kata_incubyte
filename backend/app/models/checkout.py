"""Short-lived seat holds and the simulated payment ledger."""
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, func, select
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        Index("ix_hold_event_expiry", "event_id", "expires_at"),
        CheckConstraint("tickets > 0 AND total_price >= 0"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tickets: Mapped[int]
    total_price: Mapped[Decimal] = mapped_column(Numeric(22, 2))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cancelled: Mapped[bool] = mapped_column(server_default="false")
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id"), unique=True)


def held_seats(event_id):
    """A hold expires on the database clock, independent of browser activity."""
    return (
        select(func.coalesce(func.sum(Reservation.tickets), 0))
        .where(
            Reservation.event_id == event_id,
            Reservation.booking_id.is_(None),
            ~Reservation.cancelled,
            Reservation.expires_at > func.statement_timestamp(),
        )
        .correlate_except(Reservation)
        .scalar_subquery()
    )


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("status IN ('paid','refunded')"),
        CheckConstraint("amount >= 0"),
    )

    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"), primary_key=True)
    reference: Mapped[str] = mapped_column(String(32), unique=True, default=lambda: uuid4().hex)
    method: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal] = mapped_column(Numeric(22, 2))
    status: Mapped[str] = mapped_column(String(10), default="paid")
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
