# IRL booking API

[Live app](https://incubyteassessmentkata.netlify.app/) · [Swagger UI](https://incubyte-backend-seven.vercel.app/docs) · [OpenAPI schema](https://incubyte-backend-seven.vercel.app/openapi.json) · [Health check](https://incubyte-backend-seven.vercel.app/health)

FastAPI handles authentication, event inventory and bookings. PostgreSQL stores users, events, reservations, bookings, simulated payments and retry results.

[API reference](docs/API.md) · [Authentication](docs/api/auth.md) · [Events and admin](docs/api/events.md) · [Bookings](docs/api/bookings.md) · [Health](docs/api/health.md)

## Local setup

For a seeded demo, use the [Docker quick start](../README.md#quick-start-for-judges). For development, use Python 3.11 and PostgreSQL 16. Run these PowerShell commands from the repository root.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -c "import secrets; print(secrets.token_hex(32))"
```

Save the generated key as `JWT_SECRET_KEY` in `backend/.env`. Create an empty `tickets` database owned by your local PostgreSQL user. Set `APP_ENV=local` and fill in the connection fields from [the environment template](.env.example).

### Environment variables

| Variable | Value |
| --- | --- |
| `APP_ENV` | `local` uses the PG fields. `production` requires `DATABASE_URL`. The default, `auto`, prefers the URL and falls back to the PG fields. |
| `PGHOST`, `PGPORT`, `PGDATABASE` | Local defaults are `localhost`, `5432` and `tickets`. |
| `PGUSER`, `PGPASSWORD` | Credentials for the local database owner. |
| `DATABASE_URL` | Full PostgreSQL connection URL. Keep the SSL parameters supplied by Neon. |
| `JWT_SECRET_KEY` | Private signing key of at least 32 bytes. Generate a separate key for production. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Defaults to `30`. Valid range is 1 to 1440. |
| `TEST_DATABASE_URL` | Separate disposable PostgreSQL database for integration tests. |

Shell and hosting variables take precedence over `.env`. Keep credentials out of Git and frontend settings.

### Gmail delivery

IRL sends mail using Python's built-in SMTP client over TLS on port 465.
A dedicated Gmail account works without a custom domain. Enable Google
[2-Step Verification and create an app password](https://support.google.com/accounts/answer/185833).
Use the [app password page](https://myaccount.google.com/apppasswords) when signed in as the sender.

Set `GMAIL_ADDRESS` to that mailbox and `GMAIL_APP_PASSWORD` to the generated app
password in the private `backend/.env` locally and in Vercel backend environment
variables for production. Keep both out of the frontend and Git. Restart the
local API or redeploy after configuration. Docker Compose accepts the same
variables from its shell. Seeded demo accounts work without a sender.

Apply migration 009 to the target database **before deploying** the new API.
It preserves access for existing users. Re-running it leaves pending users
unverified. Verify delivery with a mailbox you control by signing up, confirming
the code and using **Forgot password?**. Check the spam folder as well.
Automated tests intercept delivery and never contact a real inbox.

### Start the API

For an **empty database**, create the tables once from `backend/`.

```powershell
python -c "import app.models; from app.db import Base, engine; Base.metadata.create_all(engine)"
```

Optionally run [`python sample_events.py`](sample_events.py) to add sample events or [`python create_admin.py`](create_admin.py) to create an administrator. Public registration creates customer accounts.

```powershell
python -m uvicorn main:app --reload
```

Open [local Swagger UI](http://127.0.0.1:8000/docs) or [start the frontend](../frontend/README.md#local-setup).

## Upgrade an existing database

Check the target in `APP_ENV` and the connection settings. From `backend/`, run `python migrate.py` before deploying the updated API. The [migration runner](migrate.py) applies the [SQL migrations](migrations/) in one transaction against the application database. Schedule a quiet period because upgrades can block writes. Lock acquisition times out after five seconds.

## Tests

Create a separate `tickets_test` database and set `TEST_DATABASE_URL` to its connection URL. The test user needs permission to create schemas. Database tests skip when the URL is missing.

```powershell
python -m pytest -q
ruff check .
```

## Vercel

Import `backend` as a standalone FastAPI project. Vercel loads `app` from [main.py](main.py) and dependencies from [requirements.txt](requirements.txt). Set `APP_ENV=production`, `DATABASE_URL` and `JWT_SECRET_KEY` in Vercel. Initialize or upgrade the database before deployment.

The [health endpoint](https://incubyte-backend-seven.vercel.app/health) checks the API process only. Sign in and fetch events to verify database access.

## My AI Usage

I used OpenAI Codex to write tests and implement the PostgreSQL models, authentication and booking workflows. Concurrency tests covered competing bookings and retries. [Session notes](../prompts/)
