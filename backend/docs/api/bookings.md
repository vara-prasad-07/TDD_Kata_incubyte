# Bookings API

[API index](../API.md) | [Common errors](../API.md#common-errors)

## GET /api/admin/events/{id}/bookings

**Purpose:** View an event's bookings with pagination and optional status filtering.

For ticket totals, current seats, and confirmed booking value, see the
[admin event summary](events.md#get-apiadmineventsidsummary).

**Authentication and authorization:** Requires `Authorization: Bearer <access_token>`
for an existing user whose current database role is admin. Demotion takes effect
on the next request with the same token. Regular users cannot access this listing,
including when they have booked the event.

**Request:** Positive integer event `id` in the path. No body.

| Query parameter | Meaning / validation |
| --- | --- |
| `page` | Page number, default `1`; integer from `1` to `2147483647`. |
| `page_size` | Maximum items per page, default `20`; integer from `1` to `100`. |
| `status` | Optional exact value `confirmed` or `cancelled`; omitted returns both statuses. |

```sh
curl 'http://localhost:8000/api/admin/events/3/bookings?page=1&page_size=20&status=confirmed' \
  --header 'Authorization: Bearer <admin_access_token>'
```

**Success - 200 OK:** A page with booking records and minimal customer details:

```json
{
  "items": [
    {
      "id": 1,
      "event_id": 3,
      "tickets": 2,
      "total_price": "39.90",
      "booked_at": "2030-05-01T12:00:00Z",
      "status": "confirmed",
      "customer": {
        "id": 7,
        "email": "guest@example.com"
      }
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

**Business rules:**

- Only bookings for the requested event are returned. Past and sold-out events
  remain accessible. Admins can view bookings across customers for that event.
- Status filtering applies before counting and pagination. `total` is the number
  of matching booking records across all pages, not the number of tickets.
- Results are ordered by `booked_at` descending, then `id` descending for ties.
- Existing events with no matching bookings return `items: []` and `total: 0`.
  Pages beyond the results return `items: []` and retain the filtered total.
- `total_price` is the stored booking total, serialized as a decimal string.
  Current event price changes do not recalculate it. Timestamps include a timezone.
- Customer information contains only ID and current email for identification
  and contact. Passwords, password hashes, account timestamps, and admin roles
  are excluded. User details are loaded together with the selected booking page.
- Reading a page does not change bookings or seat inventory. Pagination reflects
  current data; new bookings or status changes can shift results between requests.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `403 Forbidden` | Authenticated user is not currently an admin: `{"detail": "Admin access required."}` |
| `404 Not Found` | Event does not exist: `{"detail": "Event not found."}` |
| `422 Unprocessable Entity` | Invalid/nonpositive event ID, invalid pagination values, or unsupported status. Uses the [common validation error format](../API.md#common-errors). |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## GET /api/bookings/me

**Purpose:** List the authenticated user's booking history.

**Authentication:** Requires `Authorization: Bearer <access_token>` for an
existing user. Regular users and admins can access their own history. Admins
do not receive other users' bookings through this endpoint.

**Request:** Supports [pagination](../API.md#pagination) and an optional
`group` of `upcoming`, `past` or `cancelled`. For example,
`GET /api/bookings/me?group=upcoming&page=1` returns a page with a nested
`event` on each booking. The `counts` object gives all three tab counts for
the current user, while `total` counts matches in the requested group.
Cancelled bookings only count in the cancelled group. Invalid bounds or groups
return 422. The user is determined
solely from authentication; a supplied `user_id` query parameter is ignored
and cannot select another account.

```sh
curl 'http://localhost:8000/api/bookings/me' \
  --header 'Authorization: Bearer <access_token>'
```

**Success - 200 OK:** Without paging or group filters, an array of up to 20 entries using the same booking fields as the booking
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

## GET /api/bookings/{id}

**Purpose:** Fetch one booking confirmation with event details.

**Authentication and authorization:** Requires `Authorization: Bearer <access_token>`
for the booking owner. Ownership is checked against the database on every request.
Admins may view their own confirmations but cannot view another user's booking.

**Request:** Positive integer booking `id` in the path. No body or supported query
parameters. A supplied `user_id` cannot override the authenticated user.

```sh
curl 'http://localhost:8000/api/bookings/1' \
  --header 'Authorization: Bearer <access_token>'
```

**Success - 200 OK:** One booking object with a nested `event` object:

```json
{
  "id": 1,
  "user_id": 7,
  "event_id": 3,
  "tickets": 2,
  "total_price": "39.90",
  "booked_at": "2030-05-01T12:00:00Z",
  "status": "confirmed",
  "event": {
    "id": 3,
    "event_code": "CONF-001",
    "name": "Python Conference",
    "venue": "City Hall",
    "category": "conference",
    "starts_at": "2030-06-01T18:00:00+05:30",
    "ticket_price": "25.00",
    "seats_available": 0
  }
}
```

**Business rules:**

- Includes confirmed and cancelled bookings, including past and sold-out events.
- `total_price` is the stored booking total. The nested event contains current
  event details; later event changes do not recalculate the booking total.
- Monetary values are decimal strings; timestamps include a timezone.
- Fetching a confirmation does not change the booking or available seats.
- No booking or event details are returned to a user who does not own the booking.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `403 Forbidden` | Authenticated user does not own the booking: `{"detail": "Only the booking owner can view this booking."}` |
| `404 Not Found` | Booking does not exist: `{"detail": "Booking not found."}` |
| `422 Unprocessable Entity` | Noninteger, zero, or negative booking ID. Uses the [common validation error format](../API.md#common-errors). |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## POST /api/bookings/{id}/cancel

**Purpose:** Cancel a confirmed booking before its event starts and restore
its tickets to available inventory.

**Authentication and authorization:** Requires `Authorization: Bearer <access_token>`
for the user who owns the booking. Admins can cancel their own bookings but
cannot cancel another user's booking.

**Request:** `id` is a positive integer booking ID. No body or query parameters.

```sh
curl --request POST 'http://localhost:8000/api/bookings/1/cancel' \
  --header 'Authorization: Bearer <access_token>'
```

**Success - 200 OK:** Returns the retained booking with `status: "cancelled"`.

```json
{
  "id": 1,
  "user_id": 7,
  "event_id": 3,
  "tickets": 2,
  "total_price": "39.90",
  "booked_at": "2030-05-01T12:00:00Z",
  "status": "cancelled"
}
```

**Business rules:**

- The booking must exist and belong to the authenticated user.
- Cancellation is allowed only while the event's start time is strictly after
  the current UTC time. Time is checked after acquiring the locks.
- A confirmed booking changes to cancelled, and its original ticket count is
  added to the event's current available seats in the same transaction.
- Booking ID, owner, event, tickets, stored total, and original booking time
  remain unchanged. The record remains visible in `GET /api/bookings/me`.
- Cancellation can succeed only once. Repeated requests return `409` and do not
  restore tickets again; simultaneous cancellation requests follow the same rule.
- Transactions lock the event before the booking and reload booking state after
  waiting. This coordinates cancellations with bookings, event writes, and seat
  additions without losing inventory updates.
- Restored inventory cannot exceed 2147483647. If earlier admin seat additions leave
  insufficient room for returned tickets, cancellation returns `409` and the
  booking remains confirmed.
- Rejected requests and failed transactions preserve both status and inventory.
- Cancelled booking history still prevents event deletion.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `403 Forbidden` | Authenticated user does not own the booking: `{"detail": "Only the booking owner can cancel."}` |
| `404 Not Found` | Booking does not exist: `{"detail": "Booking not found."}` |
| `409 Conflict` | `{"detail": "Booking is already cancelled."}`, `{"detail": "Event has already started."}`, or `{"detail": "Restored seats would exceed the supported limit."}` |
| `422 Unprocessable Entity` | Invalid/nonpositive booking ID. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## POST /api/events/{id}/book

**Purpose:** Book tickets for an event as the authenticated user.

**Authentication:** Requires `Authorization: Bearer <access_token>` for an
existing user. Both regular users and admins can book tickets.

**Request:** `id` is a positive integer event ID. No query parameters.
With authentication and the ticket count alone, the server uses the current
price when it locks the event. To prevent a price change from going unnoticed,
send the optional `Event-Revision: <revision>` from the [event detail response](events.md#get-apieventsid)
the customer reviewed. If the event changes, refresh the details and ask for
confirmation before submitting a new request. The inventory check still runs
under the event lock. A retry of a completed booking with the original revision
and idempotency key returns the stored response even after a price change.
If the first request omitted the revision, omit it on retries with that key too.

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
- Send a fresh `Idempotency-Key` header for each intended action (for example,
  a UUID). Retry with the same key, account, event, operation and JSON body to
  receive the original `201` response, even after later changes. Concurrent
  retries apply the change once. Without this header each POST acts independently.
- Keys accept 1 to 255 visible ASCII characters without spaces. Invalid keys return
  `422`. Reusing a successful key for another event, operation or valid payload
  returns `409`. Failed transactions do not consume keys.
- Events with bookings cannot be deleted; see [event deletion](events.md#delete-apieventsid).

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `404 Not Found` | Event does not exist: `{"detail": "Event not found."}` |
| `409 Conflict` | Event details changed, idempotency key reused with a different revision or payload, event has started: `{"detail": "Event has already started."}`, or insufficient seats: `{"detail": "Not enough seats available."}` |
| `422 Unprocessable Entity` | Invalid/nonpositive event ID, missing/invalid ticket count, extra fields, or malformed JSON. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

Unexpected database failures return `500` and do not persist a partial booking.

**Existing database setup:** Apply
[`001_widen_booking_total.sql`](../../migrations/001_widen_booking_total.sql)
before using this endpoint on an existing database. It widens stored totals to
`NUMERIC(22,2)` to support the maximum event price and ticket count without overflow.
Fresh databases created from the current models already use this precision.
