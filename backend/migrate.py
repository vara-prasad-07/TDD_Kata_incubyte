"""Upgrade an existing ticket database using the checked-in PostgreSQL scripts."""

from pathlib import Path

from sqlalchemy import Engine, inspect, text

from app.db import engine

MIGRATIONS = Path(__file__).parent / "migrations"


def upgrade(database: Engine, schema: str | None = None) -> None:
    with database.begin() as conn:
        schema = schema or conn.scalar(text("SELECT current_schema()"))
        if not schema:
            raise RuntimeError("No current PostgreSQL schema")
        conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
        conn.execute(
            text("SELECT set_config('search_path', quote_ident(:schema), true)"),
            {"schema": schema},
        )
        db = inspect(conn)
        if not {"users", "events", "bookings"} <= set(
            db.get_table_names(schema=schema)
        ):
            raise RuntimeError("Expected an existing ticket database")
        columns = db.get_columns("bookings", schema=schema)
        price = next(c["type"] for c in columns if c["name"] == "total_price")
        if str(price) == "NUMERIC(18, 2)":
            conn.exec_driver_sql(
                (MIGRATIONS / "001_widen_booking_total.sql").read_text()
            )
        elif str(price) != "NUMERIC(22, 2)":
            raise RuntimeError("Unsupported bookings.total_price type")

        conn.exec_driver_sql((MIGRATIONS / "002_idempotency_results.sql").read_text())
        cols = db.get_columns("idempotency_results", schema=schema)
        types = {c["name"]: (str(c["type"]), c["nullable"]) for c in cols}
        pk = db.get_pk_constraint("idempotency_results", schema=schema)
        if types != {
            "user_id": ("INTEGER", False),
            "key": ("VARCHAR(255)", False),
            "request": ("JSONB", False),
            "response": ("JSONB", True),
        } or pk["constrained_columns"] != ["user_id", "key"]:
            raise RuntimeError("Incompatible idempotency_results table")


if __name__ == "__main__":
    upgrade(engine)
    print("Database schema verified through migration 002.")
