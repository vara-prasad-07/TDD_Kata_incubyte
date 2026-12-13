"""Coordinate retries and inventory changes in one PostgreSQL transaction."""

from collections.abc import Callable

from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import IdempotencyResult


class IdempotencyConflictError(Exception):
    """This account already used the key for a different request."""


def execute_inventory_change(
    session: Session,
    *,
    user_id: int,
    key: str | None,
    request: dict,
    change: Callable[[], object],
    response_model: type[BaseModel],
) -> dict:
    record = None
    if key is not None:
        # A competing insert waits for commit (replay) or rollback (take over).
        claim = (
            insert(IdempotencyResult)
            .values(user_id=user_id, key=key, request=request)
            .on_conflict_do_nothing()
            .returning(IdempotencyResult)
        )
        record = session.scalar(claim)
        if record is None:
            saved = session.get_one(IdempotencyResult, (user_id, key))
            if saved.request != request:
                raise IdempotencyConflictError(
                    "Idempotency-Key already used for a different request."
                )
            return saved.response

    result = change()
    session.flush()  # Include database-generated booking fields in the snapshot.
    snapshot = response_model.model_validate(result).model_dump(mode="json")
    if record is not None:
        record.response = snapshot
    session.commit()
    return snapshot
