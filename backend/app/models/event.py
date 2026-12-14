"""Events and their currently available ticket inventory."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Index, CheckConstraint, DateTime, LargeBinary, Numeric, String, func
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

from app.db.base import Base
from .checkout import held_seats

if TYPE_CHECKING:
    from .booking import Booking


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_start_id", "starts_at", "id"),
        CheckConstraint("ticket_price >= 0", name="ck_events_ticket_price_nonnegative"),
        CheckConstraint("seats_available >= 0", name="ck_events_seats_nonnegative"),
        CheckConstraint("length(trim(event_code)) > 0", name="ck_events_code_not_blank"),
        CheckConstraint("length(trim(name)) > 0", name="ck_events_name_not_blank"),
        CheckConstraint("length(trim(venue)) > 0", name="ck_events_venue_not_blank"),
        CheckConstraint("length(trim(category)) > 0", name="ck_events_category_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    held = column_property(held_seats(id))

    @property
    def available(self) -> int:
        return self.seats_available - (self.held or 0)

    event_code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    venue: Mapped[str] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(50))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ticket_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    seats_available: Mapped[int] = mapped_column()

    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    image_key: Mapped[str | None] = mapped_column(String(32))
    image_data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)

    @property
    def image_url(self) -> str | None:
        return f"/api/events/{self.id}/image/{self.image_key}" if self.image_key else None

    # Retain booking history rather than cascading deletion of financial records.
    bookings: Mapped[list[Booking]] = relationship(
        back_populates="event", passive_deletes="all"
    )

    @property
    def revision(self) -> str:
        """Only changes to the reviewed event details invalidate a draft or quote."""
        fields = [
            self.id, self.event_code, self.name, self.venue, self.category,
            self.starts_at.astimezone(timezone.utc).isoformat(),
            format(self.ticket_price, ".2f"),
        ]
        if self.cancelled_at:
            fields.append({"cancelled": True})
        if self.city:
            fields.append({"city": self.city})
        if self.image_key:
            fields.append(self.image_key)
        return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


Index("ix_events_city_start_id", func.lower(Event.city), Event.starts_at, Event.id)
