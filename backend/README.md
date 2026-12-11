# Backend database foundation

Requires Python 3.10 or later. From `backend/`:

```powershell
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

## Configuration

PostgreSQL is required for the application and integration tests. The default
connection uses `localhost:5432`, user `postgres`, and database `tickets`.
Set `PGPASSWORD` in `backend/.env` to your local PostgreSQL password. Adjust
`PGHOST`, `PGPORT`, `PGUSER`, and `PGDATABASE` if needed. Separate fields support
passwords with special characters without URL encoding.

Create the `tickets` and `tickets_test` databases in pgAdmin, or run the following
in psql while connected to the `postgres` maintenance database, outside a transaction:

```sql
CREATE DATABASE tickets;
CREATE DATABASE tickets_test;
```

The configured user needs access to `tickets` and permission to create schemas
in `tickets_test`. Importing the application does not create databases or open
connections. An optional `DATABASE_URL` overrides the separate connection fields;
existing environment variables take precedence over `.env`. URL passwords must
be percent-encoded when they contain reserved characters. Both `postgresql://`
and `postgresql+psycopg://` select the psycopg 3 driver. Other databases are rejected.

## Verification

From `backend/`, verify the application database:

```powershell
python -c "from app.db import engine; from sqlalchemy import text; c = engine.connect(); print(c.scalar(text('SELECT current_database()'))); c.close()"
```

Set `TEST_DATABASE_URL` in `.env` to the connection URL for `tickets_test`, then run:

```powershell
python -m pytest tests -q
```

Each integration test creates a unique schema in the test database and removes
that schema afterward. Tables in other schemas are left intact. If
`TEST_DATABASE_URL` is unset, the six integration tests are explicitly skipped;
the three engine configuration tests still run. Configured connection errors
fail the integration tests rather than skipping them.

## Using the database layer

- `app/db/base.py`: all future ORM models inherit `Base`.
- `app/db/connection.py`: PostgreSQL configuration and pooled engine creation.
- `app/db/session.py`: `SessionLocal` factory and `get_db` dependency.

Future synchronous FastAPI routes can inject a session with `Depends(get_db)`.
Each dependency call yields a separate session, rolls back on errors, and always
closes the session. Services must call `session.commit()` explicitly after all
related writes succeed. Uncommitted writes are discarded when the session closes.
Do not share a session between requests or concurrent tasks.

For scripts, `with SessionLocal.begin() as session:` provides a transaction that
commits on success, rolls back on failure, and closes automatically.

No application tables or migrations are created by importing this package.
Once models exist, import them before using `Base.metadata` with migrations
or explicit schema creation. Existing API stubs have not been changed.

## My AI Usage

OpenAI Codex was used to read the assessment, implement the database foundation,
and write and run database tests. The tests cover persistence, transaction
cleanup, independent sessions, and PostgreSQL foreign keys. Codex also converted
the initial SQLite setup to PostgreSQL and added psycopg configuration. This
helped establish the database foundation before implementing booking logic;
application behavior and model design still require review as development continues.
