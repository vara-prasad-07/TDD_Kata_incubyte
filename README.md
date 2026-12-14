# IRL | Event ticket booking

[![CI](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml)

[Live application](https://incubyteassessmentkata.netlify.app/) · [Interactive API](https://incubyte-backend-seven.vercel.app/docs) · [API reference](backend/docs/API.md) · [Assessment brief](Event%20Ticket%20Booking%20System%20Incubyte%20Assessment.pdf)

IRL lets customers find events by city, name, venue, category, date and price. Customers can [reserve seats for up to five minutes and simulate payment](backend/docs/api/checkout.md), view their tickets and cancel before an event starts. Administrators manage events, add seats and review bookings.

[Docker demo](#quick-start-for-judges) · [Screenshots](#screenshots) · [System architecture](#system-architecture) · [Tech stack](#tech-stack) · [Database schema](#database-schema) · [Challenges](#challenges) · [CI/CD](#cicd-architecture) · [Manual setup](#manual-setup) · [Environment variables](#environment-variables) · [Test report](#test-report) · [My AI Usage](#my-ai-usage)

## Screenshots

| Explore events | Admin dashboard |
| --- | --- |
| ![Customer event catalogue](frontend/screens/explore.png) | ![Administrator dashboard](frontend/screens/dashboard.png) |

[Ticket selection](frontend/screens/event.png) · [Payment page](frontend/screens/checkout.png) · [Mobile checkout](frontend/screens/checkout-mobile.png) · [Booking confirmation](frontend/screens/receipt.png) · [My bookings](frontend/screens/wallet.png) · [Mobile catalogue](frontend/screens/explore-mobile.png) · [Mobile dashboard](frontend/screens/dashboard-mobile.png)

## System architecture

### How a customer books two concert tickets

Imagine an organizer puts **10 seats** on sale. You want **2 tickets**. Follow the numbered steps down the left. The right side shows what the organizer sees and what happens if you can’t complete the booking.

![An organizer publishes a concert. A customer signs in, selects two tickets and starts checkout. IRL checks availability, holds the seats and confirms the booking after simulated payment. Side paths show sold-out seats, expiry, retries and cancellations.](docs/diagrams/booking-flow.drawio.svg)

**Why does the seat count change before you pay?** While you check out, other customers see **8 seats available**. If you pay, the two tickets are yours. If you cancel checkout or the timer runs out, the count returns to **10**, assuming nobody else booked and the event is still open. The hold ends after five minutes or at showtime, whichever comes first.

### What happens when you click Book tickets?

Follow the purple arrows from your browser to the database, then the green arrows back to your screen. The blue path shows how IRL sends email codes during signup and password recovery.

![The website sends a ticket request to the booking service. The service checks and saves seat availability in the shared database, then sends the result back to the website. Gmail delivers account verification codes.](docs/diagrams/architecture.drawio.svg)

- **The website** shows you the countdown and your tickets. It gives organizers a dashboard to add seats, review sales and cancel an event.
- **The booking service** decides whether the seats are yours to book. Even if two people click at the same moment, only one can hold the last seat.
- **The database** keeps the customer receipt and the organizer’s report in sync. When payment succeeds, IRL saves the booking, the simulated payment and the seat count together.
- **Email** verifies new accounts and helps people reset forgotten passwords. The local judge demo skips email, so you can try booking without setting up Gmail.

For implementation details, see the [checkout page](frontend/src/Checkout.jsx), [booking rules](backend/app/api/checkout.py), [account verification](backend/docs/api/auth.md#email-verification-and-recovery) and [admin reports](backend/app/api/admin_events.py).

## Tech stack

| Layer | Technologies |
| --- | --- |
| [Frontend](frontend/package.json) | JavaScript, React 19, React Router 7, Tailwind CSS 4, Vite 8 |
| [Backend](backend/requirements.txt) | Python 3.11, FastAPI, Pydantic 2, Uvicorn |
| Authentication | Argon2 passwords, JWT sessions and [email verification via Python and Gmail SMTP](backend/README.md#gmail-delivery) |
| Data | PostgreSQL, SQLAlchemy 2, psycopg 3, [SQL migrations](backend/migrations/) |
| Testing and CI | pytest, Vitest, React Testing Library, Ruff, ESLint, GitHub Actions |
| Deployment | Netlify, Vercel and Neon for the hosted app. Docker Compose with PostgreSQL 16 for the local demo |

## Database schema

![PostgreSQL relationships among users, email verifications, events, reservations, bookings, payments and idempotency results.](docs/diagrams/schema.drawio.svg)

`PK` = primary key · `FK` = foreign key · `UQ` = unique · `?` = nullable · `0..1` = optional · `0..*` = zero or more

- **Email verifications** store keyed hashes, expiration times and attempt counts. Only the newest code for each account and purpose can be used.
- **Users and events** each have many reservations and bookings. A reservation's `booking_id` stays empty until payment succeeds.
- **Bookings and payments** preserve the original price and transaction reference. Each booking can have at most one simulated payment. Older and direct API bookings can have none.
- **Idempotency results** store a request and its response under the composite key `(user_id, key)`. Two accounts can safely use the same key.

[SQLAlchemy models](backend/app/models/) · [Database migrations](backend/migrations/) · [Checkout API](backend/docs/api/checkout.md)

## Challenges

### Two customers want the last seat

Both customers can see one seat left before either clicks **Book tickets**. The [inventory code](backend/app/services/event.py) locks the event row and reads active holds again after acquiring the lock. The second request sees the first customer's hold and cannot reserve the same seat. [Concurrent buyer test](backend/tests/test_checkout.py)

### A response gets lost after the database commits

A retry could add seats twice or create a second reservation. The [client](frontend/src/api.jsx) keeps the original idempotency key across retries and reloads. The [API](backend/app/services/idempotency.py) replays the saved response for matching input and rejects different input under the same key. A second **Pay** request returns the booking already linked to that reservation. [Retry tests](backend/tests/test_idempotency.py)

### A customer closes the checkout tab

Closing a tab may never send a cancellation request. PostgreSQL [counts only active, unexpired holds](backend/app/models/checkout.py) when calculating availability. With ten unsold seats and four held, customers see six available. If the hold expires, the next query returns ten without a cleanup job. Refreshing checkout keeps the original deadline. [Expiry tests](backend/tests/test_checkout.py)

### An organizer cancels an event with paid tickets

Deleting the event would break the link to customers' booking history. The [cancellation transaction](backend/app/services/event.py) closes sales, invalidates active holds, cancels confirmed tickets and marks paid transactions as refunded. Earlier customer cancellations stay unchanged. Ticket holders see the organizer's cancellation in **My bookings**. [Cancellation tests](backend/tests/test_event_deletion.py)

## CI/CD architecture

The [GitHub Actions workflow](.github/workflows/ci.yml) runs three jobs in parallel. **Production deployment is opt-in.** A green CI run can finish without publishing anything. Check the [workflow history](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml) for the result of the `deploy` job.

![GitHub Actions runs backend, frontend and Docker checks. Eligible main releases verify migration approval, deploy and check Vercel, then publish and check Netlify.](docs/diagrams/pipeline.drawio.svg)

| Stage | What must pass |
| --- | --- |
| Backend | PostgreSQL 16 migration tests, pytest with at least 90% statement coverage and Ruff lint. Formatting is advisory. |
| Frontend | Vitest with at least 75% line, statement, branch and function coverage, ESLint, Prettier and a Vite production build. |
| Docker demo | [Smoke tests](.github/demo_smoke.py) check the built UI, deep links, readiness, both demo roles and available events. |
| Release | A push or manual run on the latest `main` commit must pass all three jobs. The workflow checks migration approval, required secrets and the frontend API destination. |
| Vercel | Deploy the backend from the tested commit. Check `/health` and [`/api/ready`](backend/docs/api/health.md#get-apiready) for JWT configuration, database access, mapped columns and the expected commit. |
| Netlify | Publish the saved frontend build without rebuilding. [Production checks](.github/production_smoke.py) compare the live JavaScript with the CI artifact and verify the API release through Netlify's proxy. |

## Quick start for judges

Install Docker Desktop or Docker Engine with Compose v2.20 or later. Start the demo from the repository root.

```sh
docker compose up --build
```

Open [IRL on port 8088](http://localhost:8088) when the app logs `Application startup complete`. The [Compose demo](compose.yaml) builds the frontend and runs FastAPI and PostgreSQL 16. It creates seven sample events and two accounts on first startup. No local `.env` file or Gmail credentials are needed.

**Judges can create a customer account and sign in immediately.** The local demo skips email verification and hides email recovery. Use a test address and a disposable password, or sign in with a seeded account below. Production requires an email code for new accounts.

| Docker demo only | Email | Password |
| --- | --- | --- |
| Customer | `customer@example.com` | `Demo1234!` |
| Administrator | `admin@example.com` | `Demo1234!` |

1. Sign in as the customer, select **All cities** and select two seats. Click **Book tickets**, choose a payment method and click **Pay**. No real funds are transferred.
2. Open **My bookings**, cancel the booking and check **My cancellations** under your profile.
3. Sign in as the administrator. Open **Manage events** to add seats, then check the event's booking report.

[Swagger UI](http://localhost:8088/docs) runs on the same port. If port 8088 is busy, set `IRL_PORT` before starting Compose. Press Ctrl+C and run `docker compose down` to stop. The database volume persists. Use `docker compose down --volumes` only to erase the demo data and start over.

## Manual setup

Use Python 3.11, PostgreSQL 16 and Node.js 24. The commands below use PowerShell. Start each terminal in the repository root.

### 1. Create local databases

In pgAdmin or `psql`, connect to the `postgres` database as a user with permission to create databases. Run each statement once. The second database is for tests.

```sql
CREATE DATABASE tickets;
CREATE DATABASE tickets_test;
```

### 2. Configure the backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -c "import secrets; print(secrets.token_hex(32))"
```

Copy the generated value into `JWT_SECRET_KEY` in `backend/.env`. Set `APP_ENV=local` and use the PostgreSQL credentials from step 1. Replace the placeholders below with local values.

```dotenv
APP_ENV=local
LOCAL_EMAIL_VERIFICATION=off
PGHOST=localhost
PGPORT=5432
PGDATABASE=tickets
PGUSER=postgres
PGPASSWORD=<local-password>
JWT_SECRET_KEY=<generated-key>
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=30
TEST_DATABASE_URL=postgresql://postgres:<encoded-password>@localhost:5432/tickets_test
```

### 3. Start FastAPI

From `backend/`, initialize an **empty** database once. For an existing installation, follow the [upgrade procedure](backend/README.md#upgrade-an-existing-database).

```powershell
python -c "import app.models; from app.db import Base, engine; Base.metadata.create_all(engine)"
```

Optionally run `python sample_events.py` for sample events and `python create_admin.py` to create an administrator. Register customer accounts through the app.

```powershell
python -m uvicorn main:app --reload
```

Check [API health](http://127.0.0.1:8000/health) or open [Swagger UI](http://127.0.0.1:8000/docs). Keep this terminal running.

### 4. Start React

Start Vite in the second terminal.

```powershell
cd frontend
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173). Vite forwards `/api` requests to the local FastAPI server.

## Environment variables

| Setting | Local development | Hosted application |
| --- | --- | --- |
| Backend `APP_ENV` | `local` uses the five `PG` fields above | `production` requires `DATABASE_URL` |
| Backend `DATABASE_URL` | Ignored in local mode | Full Neon URL including SSL parameters, stored in Vercel |
| Backend `LOCAL_EMAIL_VERIFICATION` | `off` by default on a local database. Use `on` to test real email codes | Ignored. Verification is mandatory |
| Backend `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` | Optional when testing email delivery | [Configure the sender](backend/README.md#gmail-delivery) in Vercel |
| Backend `JWT_SECRET_KEY` | Private key of at least 32 bytes | Separate production key in Vercel |
| Backend `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Defaults to 30 | Same default, configurable from 1 to 1440 |
| Backend `TEST_DATABASE_URL` | Disposable test database only | Leave unset |
| Frontend `IRL_API` | [Development](frontend/.env.development) uses `http://127.0.0.1:8000` | [Production](frontend/.env.production) uses `https://incubyte-backend-seven.vercel.app` |

If `APP_ENV` is omitted, `auto` prefers `DATABASE_URL` and falls back to the local connection fields. Shell variables override values in `backend/.env`. See the [environment template](backend/.env.example). Percent-encode special characters in URL passwords. Keep database credentials and signing keys out of Git and frontend settings.

**Preview uses the live API by default.** To test a production build locally, set `$env:IRL_API = 'http://127.0.0.1:8000'` before running `npm run build` and `npm run preview` in the same terminal. Use an origin without `/api`.

[Backend setup and Vercel settings](backend/README.md) · [Frontend setup and Netlify settings](frontend/README.md) · [Auth](backend/docs/api/auth.md) · [Events](backend/docs/api/events.md) · [Bookings](backend/docs/api/bookings.md)

## Test report

Local run on 14 December 2026 with a separate PostgreSQL test database.

| Suite | Result | Coverage |
| --- | --- | --- |
| Backend · pytest | 463 passed before the local signup change, 90 focused tests passed afterward | 98.56% of statements in the full run |
| Frontend · Vitest | 63 passed | 89.21% of lines |

To reproduce the results, stop the development servers and use the two terminals from the manual setup. Database integration tests skip when `TEST_DATABASE_URL` is missing. The test user needs permission to create schemas in `tickets_test`.

```powershell
# backend/ with the virtual environment active
python -m pytest -q -rs --cov=app --cov=main --cov-report=term --cov-fail-under=90
python -m ruff check .
```

```powershell
# frontend/
npm run test:ci
npm run lint
npm run build
```

[GitHub Actions](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml) runs the [migration tests](backend/tests/test_migrations.py) separately and checks the Docker demo. Download `backend-reports` and `frontend-reports` from a workflow run for JUnit results and HTML coverage. The [Chromium integration test](frontend/README.md#test-report) runs separately.

## My AI Usage

I used OpenAI Codex to turn booking rules into test cases, implement FastAPI handlers and React screens, and configure CI. For example, the seat inventory work started with a [failing cancellation test](https://github.com/vara-prasad-07/TDD_Kata_incubyte/commit/b937b7bd1059dfbc365d55221d2a47296372a05b). The [fix](https://github.com/vara-prasad-07/TDD_Kata_incubyte/commit/ef527b00150b6c018d05be64ca66886b0dab6776) reserved capacity for tickets that could still be cancelled. A [refactor](https://github.com/vara-prasad-07/TDD_Kata_incubyte/commit/310ff63ec272b69e0c284f38e091fc3c71b904e2) then shared the capacity check across both operations.

Codex helped me try edge cases quickly. The most useful finding came from reviewing the test fixtures together. A missing test database URL let the suite finish while skipping PostgreSQL integration tests. I added a [CI check](.github/workflows/ci.yml) for that variable so a passing run includes the database checks. I also used Chromium to check customer and admin layouts at desktop and mobile widths.

[Saved conversations](prompts/) · [Backend notes](backend/README.md#my-ai-usage) · [Frontend notes](frontend/README.md#my-ai-usage)
