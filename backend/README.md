# Event ticket booking backend

See [API reference](docs/API.md) for implemented endpoints, requests, responses,
and business rules.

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
connections. With `APP_ENV=local`, only the separate PG fields are used. Set
`APP_ENV=production` on Vercel to require `DATABASE_URL`. The default
`APP_ENV=auto` prefers `DATABASE_URL` and otherwise uses the PG fields.
Existing environment variables take precedence over `.env`. URL passwords must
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
`TEST_DATABASE_URL` is unset, integration tests are explicitly skipped;
the three engine configuration tests still run. Configured connection errors
fail the integration tests rather than skipping them.

## Using the database layer

- `app/db/base.py`: all ORM models inherit `Base`.
- `app/db/connection.py`: PostgreSQL configuration and pooled engine creation.
- `app/db/session.py`: `SessionLocal` factory and `get_db` dependency.

Synchronous FastAPI routes can inject a session with `Depends(get_db)`.
Each dependency call yields a separate session, rolls back on errors, and always
closes the session. Services must call `session.commit()` explicitly after all
related writes succeed. Uncommitted writes are discarded when the session closes.
Do not share a session between requests or concurrent tasks.

For scripts, `with SessionLocal.begin() as session:` provides a transaction that
commits on success, rolls back on failure, and closes automatically.

No application tables or migrations are created by importing this package.
Import `app.models` before using `Base.metadata` with migrations or explicit
schema creation.

## Public registration

For an empty database, create the application tables once, then start the server
from `backend/`:

```powershell
python -c "import app.models; from app.db import Base, engine; Base.metadata.create_all(engine)"
python -m uvicorn main:app --reload
```

`create_all` creates missing tables; it does not migrate existing tables. For an existing database, follow [the upgrade procedure](#upgrade-an-existing-database) before starting the server.

`POST /api/auth/register` is public and accepts JSON:

```json
{
  "email": "guest@example.com",
  "password": "a sufficiently long password"
}
```

- `201 Created`: returns `id`, normalized `email`, `is_admin: false`, and `created_at`.
- `409 Conflict`: `{"detail": "Email already registered."}` for an existing email,
  including concurrent requests and different capitalization.
- `422 Unprocessable Entity`: malformed JSON, invalid/missing fields, or extra fields.

Emails are validated, surrounding whitespace is removed, and the entire address
is lowercased. Login uses the same normalization. Passwords must be
6-128 characters; spaces and Unicode are preserved without trimming. Passwords
are hashed using pwdlib's recommended Argon2id settings with a fresh random salt.
Neither passwords nor hashes appear in API responses. Validation errors omit
input values and context so a missing field cannot cause the submitted password
to be echoed. Client-supplied fields such as `is_admin`, `id`, and `password_hash`
are rejected. Registration does not issue a login token.

The database's unique constraint handles duplicate registrations atomically.
Failed inserts are rolled back; unrelated database integrity errors are not
misreported as duplicate emails. The endpoint uses synchronous request handlers
so database work and password hashing run outside the async event loop.

For deployment, serve over HTTPS and apply request-size and registration-rate
limits at the reverse proxy/API gateway. These limits are not implemented in this
application yet. Email ownership verification is also not implemented.

## Login and JWT authentication

`POST /api/auth/login` accepts JSON with the same `email` and `password` fields
as registration. It checks the account in PostgreSQL and verifies the stored
Argon2 password hash before issuing a token. Login preserves password whitespace
and accepts 1-128 characters so it does not apply registration's new-password
minimum to existing credentials.

Generate a private signing key and set it in the ignored `backend/.env` file:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

```dotenv
JWT_SECRET_KEY=<paste the generated key here>
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=30
```

Keep the same secret across application workers and restarts. There is no
hardcoded or randomly generated per-process fallback. The key must contain at
least 32 bytes; the lifetime must be an integer between 1 and 1440 minutes.
Restart the server after configuration changes. Changing the secret invalidates
previous tokens.

- `200 OK`: returns `access_token`, `token_type: "bearer"`, and `expires_in`
  in seconds (1800 by default). Token responses have `Cache-Control: no-store`.
- `401 Unauthorized`: `{"detail": "Invalid email or password."}` for both
  unknown emails and incorrect passwords, with `WWW-Authenticate: Bearer`.
  Unknown accounts still perform a hash verification to reduce timing differences.
- `422 Unprocessable Entity`: malformed JSON, missing/invalid fields, or extra fields.
- `503 Service Unavailable`: missing/invalid JWT configuration; no token is issued.

Send the token with `Authorization: Bearer <access_token>`. Protected
routes can use `Depends(get_current_user)` from `app.api.dependencies`.
This dependency fixes the accepted algorithm to HS256 and verifies the signature,
expiry, issuer, audience, and required claims. Invalid/missing tokens and deleted
users return `401`. Tokens contain a user ID in `sub`, issue and expiry times,
issuer/audience, and a unique token ID. They contain no passwords or admin flags;
the dependency reads the current account and permissions from PostgreSQL.

Access tokens expire and require another login; refresh tokens and a logout
revocation list are not implemented. Apply login rate limits at the API gateway
and serve the API over HTTPS in deployment.

## Current account

`GET /api/auth/me` requires a bearer token and returns exactly `id`, `email`,
and `is_admin` for the authenticated user. The account is read from PostgreSQL
on every request, so promotion, demotion, and email changes appear without
another login. Deleted accounts and missing/invalid/expired tokens return `401`.
Successful responses use `Cache-Control: no-store` and `Pragma: no-cache`.
See the [current account reference](docs/api/auth.md#get-apiauthme) for the
response and errors. Account and navigation screens can use the role to show
controls; server endpoints still enforce authorization independently.

## Event listing, search, and detail

`GET /api/events` lists upcoming events for authenticated users.
`GET /api/events/search` searches events using optional `name`, `venue`,
`category`, `date_from`, `date_to`, `min_price`, and `max_price` query parameters.
Unknown search parameters return `422`. Search includes past events and combines supplied filters with AND. Both routes
require a bearer token. Send `?page=1&page_size=20` for a page with an exact
total. Unpaged arrays are limited to 20. See [pagination](docs/API.md#pagination)
for sorting, limits and client migration notes.
See the [Events API reference](docs/api/events.md) for matching rules,
inclusive range boundaries, validation, and a search example.

`GET /api/events/{id}` fetches a single event for its detail page with a bearer
token. Regular users and admins can fetch past and sold-out events. It returns
the shared event fields and a `revision` string, `404` when absent, and `422` for an invalid
ID. See the [event detail reference](docs/api/events.md#get-apieventsid) for an
example response and authentication errors.

## Admin event creation

`POST /api/events` requires an admin's bearer token. See [event creation documentation](docs/api/events.md#post-apievents)
for the body, validation rules, and responses. `get_current_admin` builds on
`get_current_user`: missing/invalid authentication returns `401`, while an
authenticated non-admin receives `403`. The current database role is checked
on every request.

For local development, register an account and promote it through a trusted
database connection, for example in pgAdmin connected to `tickets`:

```sql
UPDATE users SET is_admin = TRUE
WHERE email = 'admin@example.com'
RETURNING id, email, is_admin;
```

Replace the email with the existing account's normalized email. No returned row
means that account does not exist. Admins use the normal login endpoint. Setting
`is_admin = FALSE` revokes admin access. Public registration never grants admin
permissions; there is no public promotion endpoint.

Event creation commits atomically and relies on PostgreSQL's unique constraint
for event-code conflicts, including concurrent requests. A duplicate returns
`409` and the failed insert is rolled back. Unrelated integrity errors are not
reported as duplicate codes.

The editor proposes a readable code from the event name and a random suffix.
Create and update requests require a future start, including a timezone.
The editor uses the browser's local time. See [event photos](docs/api/events.md#event-photos)
for optional uploads, removal and link visibility.

## Admin event updates

`PUT /api/events/{id}` requires an admin bearer token and all six detail fields:
`event_code`, `name`, `venue`, `category`, `starts_at`, and `ticket_price`.
It preserves available seats; sending `seats_available` returns `422` without
changing any fields. This prevents a stale edit form from restoring booked seats.
The response still includes the existing ID and current available-seat count.
Missing events return `404`; duplicate codes return `409` and roll back all changes.
Clients previously sending a creation body must remove `seats_available` from
PUT requests. Creation still requires initial seats; intentional increases use
`POST /api/events/{id}/add-seats`.
The web editor sends the original detail GET's `revision` as `Event-Revision`.
Direct clients may omit it for an unconditional edit that can overwrite changes.
With the header, if another editor changed the event, `412`
leaves the saved details intact. Reload and reconcile the draft before retrying.
See [event update documentation](docs/api/events.md#put-apieventsid) for the
request, response, authorization rules, and errors.

## Admin event deletion

`DELETE /api/events/{id}` requires an admin bearer token. It permanently deletes
an event without bookings and returns `204` with an empty body. Missing events
return `404`. Any booking, including a cancelled booking, prevents deletion with
`409`; the event and booking history remain intact.
See [event deletion documentation](docs/api/events.md#delete-apieventsid) for
the request, errors, and concurrency behavior.

## Adding event seats

`POST /api/events/{id}/add-seats` requires an admin bearer token and accepts
`{"seats": 3}`. It adds to the current available-seat count and returns the
updated event with `200`. Seat counts must be positive JSON integers. A
seat addition that would raise available seats plus confirmed tickets above
2,147,483,647 returns `409` without changes. This preserves cancellation capacity.
Row locking coordinates increments with bookings and other event writes.
See [add-seats documentation](docs/api/events.md#post-apieventsidadd-seats) for
the request, validation, errors, and retry behavior.

## Event booking

`POST /api/events/{id}/book` accepts `{"tickets": 2}` with a user's bearer token.
Without `Event-Revision`, the booking uses the current price under the event lock.
The web checkout sends the revision the customer reviewed. With this optional
header, a change to event details returns `409` and requires a fresh review
and confirmation. Reuse the original revision and key on uncertain retries.
A successful request returns `201` with a confirmed booking and reduces available seats atomically.
Past/started events and insufficient seats return `409`. The user and total price
come from authentication and the event; clients cannot override them.
See [booking documentation](docs/api/bookings.md#post-apieventsidbook) for the
response, validation, price history, concurrency, and retry behavior.

## Upgrade an existing database

From `backend/`, verify the application database settings in the environment or
`.env`, then run this once before deploying the new API. The command uses the
application connection and its current schema. It does not use `TEST_DATABASE_URL`.

```powershell
python migrate.py
```

The upgrade applies the SQL files in order within one transaction. Migration
001 widens `bookings.total_price` from `NUMERIC(18,2)` to `NUMERIC(22,2)`.
Migration 002 creates `idempotency_results`. Migration 003 adds ordered
indexes for event dates and booking history by user or event. Migration 004
adds nullable photo storage to events. Migration 005 adds a session version
to each user for [password changes](docs/api/auth.md#signed-in-password-changes).
Migration 006 adds an optional event city and an index for city and date queries.
Apply migrations before upgrading the API. Index creation
can block writes, so schedule upgrades of large databases accordingly. Already upgraded objects are
checked and skipped. A failed check rolls back the transaction. Unexpected price
types or incompatible replay tables require investigation before retrying.
Schedule the upgrade for a quiet period because altering bookings needs an
exclusive table lock. Lock acquisition times out after five seconds.

Run `python -m pytest -v tests/test_migrations.py` with a separate
`TEST_DATABASE_URL` to exercise the upgrade in disposable schemas.

## Retry protection for bookings and seat additions

The optional `Idempotency-Key` header identifies one action per account across
both endpoints. Successful responses remain in `idempotency_results` without
automatic expiry. Before sending a booking or seat addition, the web app saves
the key, quantity and original booking revision in the current tab's session
storage. Unresolved attempts survive refresh and sign-in by the same account.
Retrying the same quantity for the same event and operation reuses the key.
A different quantity is a separate request. A successful response or definitive
rejection clears the attempt. A refresh alone never submits a request.

Use the retry button to resolve an uncertain request even if availability or
price has changed. Closing the tab or clearing its storage loses pending keys.
Check booking history or seat inventory before starting over in another tab.

## Admin event summary

`GET /api/admin/events/{id}/summary` requires a current admin bearer token and
returns `event_id`, `confirmed_tickets`, `cancelled_tickets`, `seats_available`,
and `confirmed_booking_value`. Ticket totals sum quantities by current booking
status. Confirmed booking value sums stored confirmed booking totals as a decimal
string, independently of current ticket prices. It must not be presented as
collected revenue: payments and refunds are not tracked.
The summary includes past and sold-out events, returns zero aggregates for an
event without bookings, and returns `404` for a missing event. All figures come
from one database statement. See the [event summary reference](docs/api/events.md#get-apiadmineventsidsummary)
for field meanings, examples, and errors.

## Admin event bookings

`GET /api/admin/events/{id}/bookings` requires a current admin bearer token and
returns `items`, filtered `total`, `page`, and `page_size`. Use `page` (default 1),
`page_size` (default 20, maximum 100), and optional `status=confirmed` or
`status=cancelled`. Results are newest first, with booking ID as a tie-breaker.
Each booking includes only the customer's ID and email alongside booking fields.
Past and sold-out events are supported; missing events return `404`, while an
existing event with no matches returns an empty page. Regular users receive `403`.
See the [admin event bookings reference](docs/api/bookings.md#get-apiadmineventsidbookings)
for the response, validation, customer fields, and errors.

## Own booking history

`GET /api/bookings/me` requires a bearer token and returns only the signed-in
user's bookings, newest first. Request `?page=1` for event details and tab
counts, or `?group=upcoming&page=1` for a specific tab. The default array
is limited to 20 entries. It includes confirmed and cancelled bookings
and past events, preserves stored booking totals, and returns `[]` when empty.
Admins also see only their own bookings. Supplying `user_id` cannot select
another user's history. See [own bookings documentation](docs/api/bookings.md#get-apibookingsme)
for the response and authentication errors.

## Booking confirmation

`GET /api/bookings/{id}` returns a booking with nested current event details for
its authenticated owner. Ownership is checked on every request; other users,
including admins, receive `403`. Missing bookings return `404`. Confirmed and
cancelled bookings remain accessible for past and sold-out events, and the stored
booking total is preserved independently of the current event price.
See the [booking confirmation reference](docs/api/bookings.md#get-apibookingsid)
for the response and errors.

## Booking cancellation

`POST /api/bookings/{id}/cancel` requires the booking owner's bearer token and
no request body. Before the event starts, it marks the booking cancelled and
restores its tickets atomically, returning the booking with `200`. Other users,
including admins, receive `403`. Repeated cancellation, started events, and
restored-seat overflow return `409` without changes. Booking history and its
stored total remain intact. See [cancellation documentation](docs/api/bookings.md#post-apibookingsidcancel)
for the response, errors, and concurrency rules.

## Application models

`app.models` exports `User`, `Event`, `Booking`, and `BookingStatus`.

- `User`: unique email, password hash, admin flag (defaults to false), and creation time.
- `Event`: unique event code, name, venue, category, timezone-aware `starts_at`,
  decimal ticket price, and available seats. Categories are free text because
  the assessment's examples are not an exhaustive list.
- `Booking`: required user and event references, positive integer ticket count,
  decimal total price, booking time, and status (`confirmed` by default or `cancelled`).

All required columns are non-null. Database checks reject blank required text,
negative prices or seats, nonpositive ticket counts, and unknown statuses.
Prices use `Decimal` with two decimal places. Booking totals are stored independently
of the event's current price. Indexes support upcoming-event queries and booking
lookups by user or event. Relationships work in both directions.

Deleting a user or event referenced by any booking is rejected, including when
the booking is cancelled. Deleting an event without bookings is allowed. An API
that needs to hide booked events should implement an explicit archival policy
rather than delete booking history.

The booking service implements creation with seat reduction and owner-only
cancellation with seat restoration atomically.
Request validation must require whole-number ticket/seat inputs, timezone-aware
dates, valid emails, and appropriate monetary precision. Authentication must
normalize emails consistently, hash passwords before storage, and control admin
assignment. The database's email and event-code uniqueness is case-sensitive.
Booking services must check event time and ownership, calculate the booking total,
and update seats and booking status in one transaction. Use a row lock or a
conditional atomic update to prevent overselling and double cancellation under
concurrent requests. A model status assignment alone does not restore seats.

## My AI Usage

OpenAI Codex was used to read the assessment, implement the database foundation,
and write and run database tests. The tests cover persistence, transaction
cleanup, independent sessions, and PostgreSQL foreign keys. Codex also converted
the initial SQLite setup to PostgreSQL and added psycopg configuration. This
helped establish the database foundation before implementing booking logic.
Codex then read the assessment to design the three application models, wrote
failing model tests first, and implemented relationships and PostgreSQL constraints.
The full suite passed with 36 tests against local PostgreSQL. This made it quicker
to verify persistence rules and identify which rules still need transactional
service logic; application behavior still requires review as development continues.
Codex also wrote failing HTTP registration tests before replacing the stub with
validated schemas, an authentication router, and a registration service. Tests
cover salted password hashing, safe responses and validation errors, rejection
of admin assignment, persistence, rollback, and concurrent duplicate registration.
After registration implementation, the full PostgreSQL suite passed: **56 tests**.
For login, Codex added tests first, database-backed credential verification,
JWT signing and validation, and a reusable current-user dependency. The tests
cover invalid credentials and input, malformed stored hashes, token tampering,
expiry, issuer/audience validation, deleted users, and current permission lookup.
The full suite then passed: **83 tests** against PostgreSQL. This helped verify
the authentication failure paths alongside the successful login flow.
For admin event creation, Codex followed red-green-refactor in local commits:
failing admin authorization tests, the authorization dependency, failing event
creation tests, then the endpoint and transactional service. Refactoring
simplified PostgreSQL conflict handling. New tests cover permissions, event
persistence, invalid fields, and concurrent duplicate codes.
After refactoring, the full PostgreSQL suite passed: **126 tests**.
For event search, Codex wrote HTTP tests before implementing the endpoint:
all 31 cases failed with 404, then passed after adding validated query filters
and SQLAlchemy queries. The tests cover authentication, each filter, combined
filters, inclusive ranges, UTC offsets, literal wildcard characters, and invalid
input. A cleanup kept the test setup explicit and reused the existing event
response schema. This helped make search behavior precise before documenting it.
After cleanup, the full PostgreSQL suite passed: **164 tests**.
For admin event updates, Codex followed red-green-refactor in separate commits:
33 failing HTTP cases, the authenticated PUT endpoint and transactional update,
then shared commit/rollback handling and simpler test assertions. Tests cover
current admin permissions, all editable fields, preserved IDs, full-body and
field validation, missing events, keeping an event's own code, duplicate-code
rollback, and concurrent code conflicts. This made the update contract and
failure behavior reviewable at each TDD stage.
After refactoring, the full PostgreSQL suite passed: **197 tests**.
For admin event deletion, Codex added 12 failing HTTP cases before implementing
the endpoint, then committed the passing implementation and refactored shared
transaction handling. Tests cover authentication, current admin permissions,
empty success responses, missing/invalid IDs, confirmed and cancelled booking
protection, and concurrent deletion. Running against PostgreSQL caught the
specific restriction error that must map to a clear `409`, helping verify that
booking history remains intact without adding complex test infrastructure.
After refactoring, the full PostgreSQL suite passed: **209 tests**.
For ticket booking, Codex followed red-green-refactor in separate commits:
27 failing HTTP cases, row-locked booking creation and seat reduction, then a
service signature independent of the HTTP request schema and API documentation.
Tests cover current-user ownership, strict ticket counts, price history, free
events, maximum supported totals, started and missing events, insufficient
inventory, rollback after flushed writes, and concurrent bookings. A test for
large valid bookings motivated a wider total-price column and a migration for
existing databases. This helped check inventory and persistence guarantees
against PostgreSQL while keeping the endpoint tests in one straightforward file.
After refactoring, the full PostgreSQL suite passed: **236 tests**. The migration
was also verified in an isolated test schema: an existing total was preserved
and the largest supported booking total was stored successfully.
For admin seat additions, Codex wrote 27 failing HTTP cases, implemented the
row-locked increment, and refactored the shared locked-event lookup across
updates, deletion, and seat additions in separate TDD commits. Tests cover
current admin permissions, strict counts, sold-out events, inventory overflow,
existing booking preservation, rollback, simultaneous increments, and an
increment racing with a booking. PostgreSQL integration tests helped verify
that seat additions preserve inventory under concurrent requests.
After refactoring, the full PostgreSQL suite passed: **263 tests**.
For own booking history, Codex followed red-green-refactor with 10 failing HTTP
cases, a current-user-scoped endpoint, and extraction of the query into the
booking service. Tests cover user isolation for regular users and admins,
attempted user-ID overrides, authentication and deleted accounts, newest-first
ordering with timestamp ties, historical totals, cancelled/past bookings, and
empty results when other users have bookings. This made the ownership boundary
explicit and verified that reading history does not alter seats or bookings.
After refactoring, the full PostgreSQL suite passed: **273 tests**.
For booking cancellation, Codex followed red-green-refactor with 20 failing HTTP
cases, owner-only cancellation and atomic ticket restoration, then shared
booking transaction handling and a small test cleanup. Tests cover ownership
for regular users and admins, retained history, started events, repeated
cancellation, invalid IDs, overflow, rollback after flush, simultaneous
cancellations, and concurrent booking/seat additions. Event-first locking and
reloading booking state after waiting prevent duplicate returns and lost seat
updates. PostgreSQL integration tests made these concurrency guarantees
reviewable alongside the endpoint's authorization and error behavior.
After refactoring, the full PostgreSQL suite passed: **293 tests**.
For event detail lookup, Codex followed red-green-refactor in separate commits:
16 failing HTTP cases, an authenticated endpoint, then extraction of the lookup
into the event service and API documentation. Tests cover regular users and
admins, exact event selection and response fields, past and sold-out events,
authentication and deleted users, missing events, and invalid IDs. The detail,
search, and upcoming-event tests passed together, checking that the new dynamic
route preserves the existing search endpoint.
After refactoring, the full PostgreSQL suite passed: **309 tests**.
For booking confirmations, Codex followed red-green-refactor in separate commits:
19 failing HTTP cases, an owner-only endpoint with nested event details, then a
shared ownership lookup for confirmation and cancellation plus API documentation.
Tests cover current event details and stored totals, confirmed/cancelled bookings,
past and sold-out events, regular/admin ownership, authentication, deleted users,
invalid/missing IDs, and attempted user-ID overrides. A repeated-request test
changes ownership in the database and checks that the same token loses access
while the current owner gains it. Confirmation and own-history tests also run
together to verify that `/api/bookings/me` remains accessible.
After refactoring, the full PostgreSQL suite passed: **328 tests**.
For the current account endpoint, Codex followed red-green-refactor in separate
commits: 12 failing HTTP cases, an authenticated endpoint using the existing
current-user dependency, then shared account response fields and documentation.
Tests cover the exact three-field response for regular users and admins,
promotion/demotion and email changes with the same token, account isolation,
missing/invalid/expired tokens, deleted accounts, JWT configuration errors,
no-store headers, and registration/login integration. Current-account, login,
and registration tests passed together, preserving the registration response's
creation timestamp while keeping it out of the current-account response.
After refactoring, the full PostgreSQL suite passed: **340 tests**.
For admin event bookings, Codex followed red-green-refactor in separate commits:
28 failing HTTP cases, a paginated admin-only endpoint, then extraction of the
filtered query into the booking service and API documentation. Tests cover live
admin permissions, customer ID/email-only responses, cross-event isolation,
stored totals, past/sold-out events, timestamp ties, multiple pages, filtered
counts, empty and out-of-range pages, missing events, and invalid parameters.
The query limits bookings in PostgreSQL and loads customer IDs/emails with the
page, avoiding a separate customer query for every booking.
After refactoring, the full PostgreSQL suite passed: **368 tests**.
For admin event summaries, Codex followed red-green-refactor in separate commits:
19 failing HTTP cases, an admin-only aggregate endpoint, then extraction into
the event service and documentation. Tests cover ticket quantities by status,
exact stored booking totals, cross-event isolation, past/sold-out events,
empty/cancelled-only/free bookings, large aggregates, current admin permissions,
deleted accounts, invalid/missing IDs, and updated figures after cancellation
and seat additions. One aggregate statement reads inventory and booking totals
from the same database snapshot. The response and docs use confirmed booking
value because the application has no payment collection records.
After refactoring, the full PostgreSQL suite passed: **387 tests**.
For stale event edits, Codex reproduced the inventory overwrite before changing
the PUT contract: the red run had 13 failures and 27 passing update cases. A
dedicated update schema now rejects seat fields, while creation still requires
initial seats. Shared validation keeps the six event-detail fields consistent
between creation and editing. Regression tests load 10 seats, book 2 tickets,
and verify that a detail edit preserves 8 or a legacy seat-bearing request fails
without changes. Concurrent tests cover editing alongside booking, cancellation,
and seat additions. The related PostgreSQL suite passed 154 tests before
refactoring. API docs explain the breaking request change and client migration.
After refactoring, the full PostgreSQL suite passed: **394 tests**. The generated
OpenAPI contract was also checked: PUT requires only the six detail fields and
forbids extras, POST still requires initial inventory, and event responses still
include current availability.
