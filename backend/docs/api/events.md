# Events API

[API index](../API.md) ? [Common errors](../API.md#common-errors)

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
