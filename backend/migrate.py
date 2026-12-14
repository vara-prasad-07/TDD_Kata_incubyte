"""Upgrade an existing ticket database using the checked-in PostgreSQL scripts."""

from pathlib import Path

from sqlalchemy import Connection, Engine, Numeric, inspect, text

from app.db import engine
from app.models import IdempotencyResult

MIGRATIONS = Path(__file__).parent / "migrations"


def _price_shape(conn: Connection, schema: str) -> tuple[int, int]:
    columns = inspect(conn).get_columns("bookings", schema=schema)
    for column in columns:
        if column["name"] == "total_price" and isinstance(column["type"], Numeric):
            price = column["type"]
            return price.precision, price.scale
    raise RuntimeError("Expected numeric bookings.total_price")


def _verify_results(conn: Connection, schema: str) -> None:
    table = IdempotencyResult.__table__
    db = inspect(conn)
    actual = {
        c["name"]: (str(c["type"]), c["nullable"])
        for c in db.get_columns(table.name, schema=schema)
    }
    expected = {
        c.name: (str(c.type.compile(dialect=conn.dialect)), c.nullable)
        for c in table.columns
    }
    pk = db.get_pk_constraint(table.name, schema=schema)
    links = db.get_foreign_keys(
        table.name, schema=schema, postgresql_ignore_search_path=True
    )
    references_user = any(
        fk["constrained_columns"] == ["user_id"]
        and fk["referred_table"] == "users"
        and fk["referred_schema"] == schema
        and fk["referred_columns"] == ["id"]
        for fk in links
    )
    if (
        actual != expected
        or pk["constrained_columns"] != table.primary_key.columns.keys()
        or not references_user
    ):
        raise RuntimeError("Incompatible idempotency_results table")


def upgrade(database: Engine, schema: str | None = None) -> None:
    """Run the scripts in one transaction, scoped to one existing schema."""
    with database.begin() as conn:
        schema = schema or conn.scalar(text("SELECT current_schema()"))
        if not schema:
            raise RuntimeError("No current PostgreSQL schema")
        conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
        conn.execute(
            text("SELECT set_config('search_path', quote_ident(:schema), true)"),
            {"schema": schema},
        )
        tables = inspect(conn).get_table_names(schema=schema)
        if not {"users", "events", "bookings"}.issubset(tables):
            raise RuntimeError("Expected an existing ticket database")
        if _price_shape(conn, schema) == (18, 2):
            conn.exec_driver_sql(
                (MIGRATIONS / "001_widen_booking_total.sql").read_text()
            )
        if _price_shape(conn, schema) != (22, 2):
            raise RuntimeError("Unsupported bookings.total_price type")
        if "idempotency_results" not in tables:
            conn.exec_driver_sql(
                (MIGRATIONS / "002_idempotency_results.sql").read_text()
            )
        _verify_results(conn, schema)
        conn.exec_driver_sql((MIGRATIONS / "003_page_indexes.sql").read_text())
        conn.exec_driver_sql((MIGRATIONS / "004_event_images.sql").read_text())
        conn.exec_driver_sql((MIGRATIONS / "005_session_version.sql").read_text())
        conn.exec_driver_sql((MIGRATIONS / "006_event_city.sql").read_text())
        conn.exec_driver_sql((MIGRATIONS / "007_event_cancellation.sql").read_text())
        conn.exec_driver_sql((MIGRATIONS / "008_checkout.sql").read_text())
        conn.exec_driver_sql((MIGRATIONS / "009_email_verification.sql").read_text())


if __name__ == "__main__":
    upgrade(engine)
    print("Database schema verified through migration 009.")
