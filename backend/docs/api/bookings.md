# Bookings API

[API index](../API.md) | [Common errors](../API.md#common-errors)

## GET /api/bookings/me

**Purpose:** List the authenticated user's booking history.

**Authentication:** Requires `Authorization: Bearer <access_token>` for an
existing user. Regular users and admins can access their own history. Admins
do not receive other users' bookings through this endpoint.

**Request:** No body or supported query parameters. The user is determined
solely from authentication; a supplied `user_id` query parameter is ignored
and cannot select another account.

```sh
curl 'http://localhost:8000/api/bookings/me' \
  --header 'Authorization: Bearer <access_token>'
```

**Success - 200 OK:** An array using the same booking fields as the booking
creation response. For example:

```json
[
  {
    "id": 1,
    "user_id": 7,
    "event_id": 3,
    "tickets": 2,
    "total_price": "39.90",
    "booked_at": "2030-05-01T12:00:00Z",
    "status": "confirmed"
  }
]
```

**Business rules:**

- Only bookings owned by the current authenticated user are returned.
- Includes confirmed and cancelled bookings, including bookings for past events.
- Results are ordered by `booked_at` descending, then `id` descending for
  matching timestamps. The newest bookings appear first.
- `total_price` is the stored booking total, returned as a decimal string;
  current event prices do not change it.
- Returns `[]` when the user has no bookings, even if other users have bookings.
- Reading history does not change booking records or seat inventory.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## POST /api/events/{id}/book

**Purpose:** Book tickets for an event as the authenticated user.

**Authentication:** Requires `Authorization: Bearer <access_token>` for an
existing user. Both regular users and admins can book tickets.

**Request:** `id` is a positive integer event ID. No query parameters.

```json
{
  "tickets": 2
}
```

`tickets` is required and must be a JSON integer from 1 to 2147483647.
Strings, booleans, fractions, null, and extra fields are rejected. The server
derives the user ID, total price, booking time, and status; clients cannot set them.

**Success - 201 Created:**

```json
{
  "id": 1,
  "user_id": 7,
  "event_id": 3,
  "tickets": 2,
  "total_price": "39.90",
  "booked_at": "2030-05-01T12:00:00Z",
  "status": "confirmed"
}
```

**Business rules:**

- The event must exist and start strictly after the current UTC time. Checks run
  after acquiring the event-row lock, so waiting for another request cannot
  permit booking an event that has since started.
- Requested tickets must not exceed available seats. Booking all remaining
  seats is allowed; sold-out events cannot be booked.
- The total is the event's current ticket price multiplied by the ticket count,
  calculated with decimal arithmetic and returned as a decimal string. Free
  events are supported.
- The booking stores its total independently; later event price changes do not
  change existing bookings.
- A confirmed booking and the seat reduction commit in one transaction. Failure
  rolls back both; rejected bookings leave inventory unchanged.
- Row locking serializes bookings for the same event and coordinates with event
  updates and deletion. Concurrent requests use the remaining seat inventory.
- Each successful request creates a new booking. There is no idempotency key;
  retrying a successful request can create another booking if seats remain.
- Events with bookings cannot be deleted; see [event deletion](events.md#delete-apieventsid).

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `404 Not Found` | Event does not exist: `{"detail": "Event not found."}` |
| `409 Conflict` | Event has started: `{"detail": "Event has already started."}`, or insufficient seats: `{"detail": "Not enough seats available."}` |
| `422 Unprocessable Entity` | Invalid/nonpositive event ID, missing/invalid ticket count, extra fields, or malformed JSON. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

Unexpected database failures return `500` and do not persist a partial booking.

**Existing database setup:** Apply
[`001_widen_booking_total.sql`](../../migrations/001_widen_booking_total.sql)
before using this endpoint on an existing database. It widens stored totals to
`NUMERIC(22,2)` to support the maximum event price and ticket count without overflow.
Fresh databases created from the current models already use this precision.
