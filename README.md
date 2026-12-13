# IRL | Event ticket booking

[![CI](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml)

[Live application](https://incubyteassessmentkata.netlify.app/) · [Interactive API](https://incubyte-backend-seven.vercel.app/docs) · [API reference](backend/docs/API.md) · [Assessment brief](Event%20Ticket%20Booking%20System%20Incubyte%20Assessment.pdf)

IRL lets customers find events by city, name, venue, category, date and price. Customers can book multiple seats, view their tickets and cancel before an event starts. Administrators manage events, add seats and review bookings.

The React and Tailwind frontend calls a FastAPI service backed by PostgreSQL. The API checks ownership and permissions, rejects duplicate event codes and locks the event row when inventory changes. Each booking retains its original total, even if an administrator changes the ticket price later. Cancelling a booking returns its seats exactly once.

[Docker demo](#quick-start-for-judges) · [Manual setup](#manual-setup) · [Environment variables](#environment-variables) · [Screenshots](#screenshots) · [Test report](#test-report) · [My AI Usage](#my-ai-usage)

## Quick start for judges

Install Docker Desktop or Docker Engine with Compose v2.20 or later. Start the demo from the repository root.

```sh
docker compose up --build
```

Open [IRL on port 8088](http://localhost:8088) when the app logs `Application startup complete`. The [Compose demo](compose.yaml) builds the frontend and runs FastAPI and PostgreSQL 16. It creates seven sample events and two accounts on first startup. No local `.env` file is needed.

| Docker demo only | Email | Password |
| --- | --- | --- |
| Customer | `customer@example.com` | `Demo1234!` |
| Administrator | `admin@example.com` | `Demo1234!` |

1. Sign in as the customer, select **All cities** and book two seats for an available event.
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
| Backend `JWT_SECRET_KEY` | Private key of at least 32 bytes | Separate production key in Vercel |
| Backend `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Defaults to 30 | Same default, configurable from 1 to 1440 |
| Backend `TEST_DATABASE_URL` | Disposable test database only | Leave unset |
| Frontend `IRL_API` | [Development](frontend/.env.development) uses `http://127.0.0.1:8000` | [Production](frontend/.env.production) uses `https://incubyte-backend-seven.vercel.app` |

If `APP_ENV` is omitted, `auto` prefers `DATABASE_URL` and falls back to the local connection fields. Shell variables override values in `backend/.env`. See the [environment template](backend/.env.example). Percent-encode special characters in URL passwords. Keep database credentials and signing keys out of Git and frontend settings.

**Preview uses the live API by default.** To test a production build locally, set `$env:IRL_API = 'http://127.0.0.1:8000'` before running `npm run build` and `npm run preview` in the same terminal. Use an origin without `/api`.

[Backend setup and Vercel settings](backend/README.md) · [Frontend setup and Netlify settings](frontend/README.md) · [Auth](backend/docs/api/auth.md) · [Events](backend/docs/api/events.md) · [Bookings](backend/docs/api/bookings.md)

## Screenshots

| Explore events | Admin dashboard |
| --- | --- |
| ![Customer event catalogue](frontend/screens/explore.png) | ![Administrator dashboard](frontend/screens/dashboard.png) |

[Ticket selection](frontend/screens/event.png) · [Booking confirmation](frontend/screens/receipt.png) · [My bookings](frontend/screens/wallet.png) · [Mobile catalogue](frontend/screens/explore-mobile.png) · [Mobile dashboard](frontend/screens/dashboard-mobile.png)

## Test report

Local run on 13 December 2026 with a separate PostgreSQL test database.

| Suite | Result | Coverage |
| --- | --- | --- |
| Backend · pytest | 443 passed | 99.00% of statements |
| Frontend · Vitest | 54 passed | 89.33% of lines |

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
