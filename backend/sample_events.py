"""Optional local examples for IRL. Run from backend/."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Event

EXAMPLES = [
    ("LUMEN", "Lumen • Live in Concert", "Concerts", "Roadrunner, Boston", 54, 142),
    ("BOSTON", "Boston vs. New York", "Sports", "TD Garden, Boston", 135, 12),
    ("CRAFT", "Systems & Craft Design Summit", "Conferences", "ICA, Boston", 240, 86),
    ("GULL", "The Seagull", "Theatre", "American Repertory Theater, Cambridge", 78, 0),
    ("LATE", "Late Night Stand-Up", "Comedy", "The Wilbur, Boston", 39, 8),
    (
        "CLAY",
        "Wheel-Thrown Stoneware",
        "Workshops",
        "Mudflat Studio, Somerville",
        95,
        18,
    ),
    ("WINTER", "The Cinematic Orchestra", "Concerts", "Symphony Hall, Boston", 68, 74),
]


def seed(session):
    start = datetime.now(timezone.utc).replace(
        hour=14, minute=30, second=0, microsecond=0
    )
    for offset, (code, name, category, venue, price, seats) in enumerate(EXAMPLES, 1):
        code = "IRL-" + code
        if session.scalar(select(Event.id).where(Event.event_code == code)):
            continue
        session.add(
            Event(
                event_code=code,
                name=name,
                category=category,
                venue=venue,
                ticket_price=price,
                seats_available=seats,
                starts_at=start + timedelta(days=offset * 3, hours=offset % 3 - 1),
            )
        )


if __name__ == "__main__":
    with SessionLocal.begin() as session:
        seed(session)
