# API reference

Local base URL: `http://localhost:8000`. Interactive documentation: `/docs`.
This document covers the four application endpoints implemented so far.
Send request bodies as JSON with `Content-Type: application/json`.

## GET /health

**Purpose:** Check that the API process responds.

**Authentication and authorization:** Public; no token or role required.

**Request:** No body or query parameters.

**Success — 200 OK:**

```json
{"status": "healthy"}
```

**Errors:** No endpoint-specific error responses.

**Business rules:** This checks the API process only; it does not check database
connectivity or JWT configuration.

## POST /api/auth/register

**Purpose:** Create a public user account.

**Authentication and authorization:** Public; no token or role required.

**Request:** No query parameters. Both body fields are required.

```json
{
  "email": "guest@example.com",
  "password": "a sufficiently long password"
}
```

| Field | Requirements |
| --- | --- |
| `email` | Valid email address, maximum 254 characters. |
| `password` | String, 6–128 characters. |

**Success — 201 Created:**

```json
{
  "id": 1,
  "email": "guest@example.com",
  "is_admin": false,
  "created_at": "2026-12-12T10:00:00Z"
}
```

**Errors:**

| Status | Reason / response |
| --- | --- |
| `409 Conflict` | Email already exists: `{"detail": "Email already registered."}` |
| `422 Unprocessable Entity` | Missing/invalid fields, extra fields, or malformed JSON. See the validation example below. |

**Business rules:**

- Email whitespace is trimmed and the entire address is lowercased before storage.
- Duplicate emails are rejected, including different capitalization and concurrent registrations.
- Every public registration creates a non-admin user. Extra fields such as `is_admin`, `id`, and `password_hash` are rejected.
- Passwords preserve spaces and Unicode and are stored as salted Argon2id hashes.
- Responses never include the password or hash. Registration does not issue a token; log in afterward.

## POST /api/auth/login

**Purpose:** Verify an existing account's credentials and issue a JWT access token.

**Authentication and authorization:** Public; no existing token required.
Both regular users and admins use this endpoint.

**Request:** No query parameters. Both body fields are required.

```json
{
  "email": "guest@example.com",
  "password": "a sufficiently long password"
}
```

| Field | Requirements |
| --- | --- |
| `email` | Valid email address, maximum 254 characters; normalized as in registration. |
| `password` | String, 1–128 characters; verified against the stored hash without trimming. |

**Success — 200 OK:**

```json
{
  "access_token": "<signed JWT>",
  "token_type": "bearer",
  "expires_in": 1800
}
```

`expires_in` is in seconds. Responses include `Cache-Control: no-store` and
`Pragma: no-cache`.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Unknown email or incorrect password: `{"detail": "Invalid email or password."}`. Includes `WWW-Authenticate: Bearer`. |
| `422 Unprocessable Entity` | Missing/invalid fields, extra fields, or malformed JSON. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

**Business rules:**

- Credentials must match an account in PostgreSQL. Failed authentication never issues a token.
- Unknown emails and wrong passwords return the same error; unknown accounts still perform a password-hash verification.
- Tokens use HS256 and expire after 30 minutes by default, configurable through `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`.
- Tokens identify the user by ID and contain no password, hash, or admin flag.
- Send tokens to protected endpoints as `Authorization: Bearer <access_token>`. Current permissions are read from the database.
- There are no refresh tokens or logout endpoint yet; log in again after expiry.

## POST /api/events

**Purpose:** Create an event.

**Authentication and authorization:** Requires `Authorization: Bearer <access_token>`
and an existing user with `is_admin: true` in the database. Regular users cannot
create events. Admins use the same login endpoint as regular users.

**Request:** No query parameters. All body fields are required.

```json
{
  "event_code": "CONF-001",
  "name": "Python Conference",
  "venue": "City Hall",
  "category": "conference",
  "starts_at": "2030-06-01T18:00:00+05:30",
  "ticket_price": "19.95",
  "seats_available": 100
}
```

| Field | Requirements |
| --- | --- |
| `event_code` | Nonblank string, maximum 50 characters; unique and case-sensitive. |
| `name` | Nonblank string, maximum 200 characters. |
| `venue` | Nonblank string, maximum 255 characters. |
| `category` | Nonblank string, maximum 50 characters; custom categories allowed. |
| `starts_at` | Valid timezone-aware date/time; include `Z` or a UTC offset. |
| `ticket_price` | Finite decimal from 0 to 9999999999.99, up to two decimal places. Send as a decimal string to preserve precision. |
| `seats_available` | JSON integer from 0 to 2147483647; strings, booleans, and fractions are rejected. |

**Success — 201 Created:**

```json
{
  "id": 1,
  "event_code": "CONF-001",
  "name": "Python Conference",
  "venue": "City Hall",
  "category": "conference",
  "starts_at": "2030-06-01T18:00:00+05:30",
  "ticket_price": "19.95",
  "seats_available": 100
}
```

The server generates `id`. Prices are returned as decimal strings.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `403 Forbidden` | Authenticated user is not an admin: `{"detail": "Admin access required."}` |
| `409 Conflict` | Duplicate event code: `{"detail": "Event code already exists."}` |
| `422 Unprocessable Entity` | Missing/invalid fields, extra fields, or malformed JSON. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

**Business rules:**

- The current database role controls access; demoting an admin takes effect without issuing a new token.
- Leading/trailing whitespace is trimmed from event code, name, venue, and category.
- Duplicate codes are rejected even under concurrent requests; existing events remain unchanged.
- Free events and zero available seats are allowed. Negative prices/seats are rejected.
- Extra fields, including client-supplied `id`, are rejected. Invalid requests create no event.
- Creation does not enforce a future start time. The assessment's prohibition on booking past events belongs to the booking API.

## Common errors

Validation failures return `422` with field locations and messages, without input
values or passwords. For example, a missing password returns:

```json
{
  "detail": [
    {
      "loc": ["body", "password"],
      "msg": "Field required",
      "type": "missing"
    }
  ]
}
```

Unexpected server or database failures return `500 Internal Server Error`;
clients should not assume a JSON error body for these failures.
