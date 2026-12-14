# Events API

For an admin's paginated event booking list and status filters, see
[`GET /api/admin/events/{id}/bookings`](bookings.md#get-apiadmineventsidbookings).

[API index](../API.md) ? [Common errors](../API.md#common-errors)

## GET /api/admin/events/{id}/summary

**Purpose:** Report ticket quantities, current available seats, and confirmed
booking value for one event.

**Authentication and authorization:** Requires `Authorization: Bearer <access_token>`
for an existing user whose current database role is admin. Role changes take
effect on the next request with the same token. Regular users cannot access the
summary, including users who have booked the event.

**Request:** Positive integer event `id` in the path. No body or supported query
parameters. The summary always includes all bookings for the event.

```sh
curl 'http://localhost:8000/api/admin/events/3/summary' \
  --header 'Authorization: Bearer <admin_access_token>'
```

**Success - 200 OK:**

```json
{
  "event_id": 3,
  "confirmed_tickets": 7,
  "cancelled_tickets": 4,
  "seats_available": 13,
  "confirmed_booking_value": "20.05"
}
```

| Field | Meaning |
| --- | --- |
| `event_id` | Requested event's ID. |
| `confirmed_tickets` | Sum of `tickets` for bookings currently marked `confirmed`. This counts tickets, not bookings. |
| `cancelled_tickets` | Sum of `tickets` for bookings currently marked `cancelled`. |
| `seats_available` | Current event inventory, including changes from bookings, cancellation, and admin seat additions. |
| `confirmed_booking_value` | Sum of stored `total_price` for confirmed bookings, returned as a decimal string. Cancelled bookings are excluded. |

**Business rules:**

- Confirmed booking value includes direct and checkout bookings. Simulated
  payments and refunds are tracked separately as `paid_total` and
  `refunded_total`. No real money is collected.
- Available seats exclude the `held_tickets` in active checkouts. Zero holds
  and payment totals with no matching records are omitted.
- Current ticket prices do not recalculate stored booking totals. Free confirmed
  bookings contribute tickets and a zero booking value.
- Only the requested event contributes to the summary. Past and sold-out events
  remain reportable, and no customer information is returned.
- An existing event without bookings returns zero ticket totals and `"0.00"`
  booking value, preserving its current available-seat count. An event with only
  cancelled bookings has zero confirmed tickets and confirmed booking value.
- Aggregates can exceed the supported quantity or value of one booking. Decimal
  arithmetic preserves monetary precision.
- The database computes all figures in one statement for a consistent snapshot,
  without modifying bookings or inventory. Later requests reflect committed changes.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `403 Forbidden` | Authenticated user is not currently an admin: `{"detail": "Admin access required."}` |
| `404 Not Found` | Event does not exist: `{"detail": "Event not found."}` |
| `422 Unprocessable Entity` | Noninteger, zero, or negative event ID. Uses the [common validation error format](../API.md#common-errors). |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## GET /api/admin/events/dashboard

Requires an admin bearer token. The response contains up to five upcoming
events in `items`, the number of upcoming events in `upcoming`, the next
seven days' event count in `week`, available seat sum in `available`, and
sold-out upcoming event count in `sold`. Metrics cover every upcoming event.
Missing credentials return 401 and regular accounts receive 403.

## GET /api/events/cities

Authenticated users can list distinct city names from upcoming events. The
customer picker combines these with a built-in list of Indian cities so new
locations entered by admins can be discovered without a frontend release.

`GET /api/events`, `GET /api/events/search` and `GET /api/events/categories`
accept an optional `city` parameter. Matching ignores case and surrounding
spaces but requires the entire name. For example, `?city=Mumbai&page=1`
excludes Navi Mumbai. The database filters before counting or paginating.
Omit the parameter to include all locations and events with no assigned city.

POST and PUT accept a `city` string of 1 to 100 characters after trimming.
The admin form requires it for new events. Earlier API clients can omit it.
On PUT, omission preserves the existing value and `null` clears it. Responses
include `city` when assigned. Changing the city changes the event revision.

## GET /api/events/categories

Authenticated users receive the sorted, distinct category names of upcoming
events. This keeps filter choices independent of the visible page.
Use `?include_past=true` to include categories from past events in the editor.
A new category becomes available when an event using it is saved.

## Event photos

POST and PUT accept an optional `image` field containing a base64 data URL
for a static JPEG, PNG or WebP up to 3 MiB and 16 megapixels. The API stores a
resized WebP (maximum 1600 pixels per side). On PUT, omit the field to keep
the current photo, send a new data URL to replace it, or send `null` to remove it.

Event responses include `image_url` only when a photo exists. Anyone with
the link can fetch it using `GET /api/events/{id}/image/{key}` without a token.
A replaced or deleted link returns `404`. Upload only photos suitable for public viewing.

## GET /api/events

To book tickets for an event, see
[`POST /api/events/{id}/book`](bookings.md#post-apieventsidbook).

**Purpose:** List upcoming events.

**Authentication:** Requires `Authorization: Bearer <access_token>` for an
existing user. Both regular users and admins can access this endpoint.

**Request:** Supports [pagination](../API.md#pagination) and `sort`.
Choose `date` (default), `low` (ascending price), or `high` (descending price).
Ties use ascending event ID. Invalid options return 422.

**Success - 200 OK:** A page or a default array of up to 20 events using the response fields shown
below for event creation (`id`, `event_code`, `name`, `venue`, `category`,
`starts_at`, `ticket_price`, `seats_available`). Prices are decimal strings.

**Business rules:**

- Only events with `starts_at` strictly after the current UTC time are returned.
- By default, events are ordered by `starts_at` ascending, then by `id` for matching times.
- Sold-out events are included; available seats do not determine whether an event is upcoming.
- Returns `[]` when there are no upcoming events, including when all events are in the past.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## GET /api/events/search

Use the same [pagination](../API.md#pagination) and sort options as upcoming
events. For example, `?category=Music&sort=low&page=2&page_size=10` returns the
second page after sorting all matching events. The optional `q` parameter
matches text across name, code, category and venue. The `status` filter accepts
`all` (default), `upcoming`, `week`, `sold`, `available` or `past`. Week,
sold-out and available filters apply to upcoming events only.

**Purpose:** Search events by name, venue, category, date range, or price range.

**Authentication:** Requires `Authorization: Bearer <access_token>` for an
existing user. Both regular users and admins can search.

**Request:** No body. All query parameters are optional. Unknown query names
return `422` with the offending parameter in `detail[].loc`. For example,
`min_prce` is rejected. Use `min_price` instead.

| Parameter | Meaning / validation |
| --- | --- |
| `name` | Case-insensitive partial name match; trimmed, nonblank, maximum 200 characters. |
| `venue` | Case-insensitive partial venue match; trimmed, nonblank, maximum 255 characters. |
| `category` | Case-insensitive exact category match; trimmed, nonblank, maximum 50 characters. |
| `date_from` | Inclusive earliest `starts_at`; timezone-aware ISO 8601 date/time with `Z` or a UTC offset. |
| `date_to` | Inclusive latest `starts_at`; timezone-aware ISO 8601 date/time with `Z` or a UTC offset. |
| `min_price` | Inclusive minimum ticket price; finite, nonnegative decimal. |
| `max_price` | Inclusive maximum ticket price; finite, nonnegative decimal. |

Example using curl (replace the token):

```sh
curl --get 'http://localhost:8000/api/events/search' \
  --header 'Authorization: Bearer <access_token>' \
  --data-urlencode 'name=Python' \
  --data-urlencode 'venue=City' \
  --data-urlencode 'category=conference' \
  --data-urlencode 'date_from=2030-06-01T00:00:00+05:30' \
  --data-urlencode 'date_to=2030-06-30T23:59:59+05:30' \
  --data-urlencode 'min_price=0' \
  --data-urlencode 'max_price=50.00'
```

URL-encode query values, especially `+` in timezone offsets (`%2B`).

**Success - 200 OK:** A page or an array of up to 20 matches with the same
event fields as `GET /api/events`. Prices are decimal strings. With no matches
the paged response has empty `items` and `total` of zero. The array response is `[]`.

**Business rules:**

- Supplied filters are combined with AND: an event must match every filter.
- An unfiltered search matches events of any date, including past and sold-out events. To restrict
  the search by time, supply `date_from` and/or `date_to`.
- By default, results are ordered by `starts_at` ascending, then `id` for matching times.
- Date/time comparisons respect UTC offsets. Both range bounds are inclusive;
  equal lower and upper bounds are allowed.
- `date_from` must not be after `date_to`; `min_price` must not exceed `max_price`.
- `%` and `_` in text filters are literal characters, not wildcard operators.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `422 Unprocessable Entity` | Invalid query values, blank text filters, dates without timezone information, negative/nonfinite prices, or reversed ranges. Uses the [common validation error format](../API.md#common-errors). |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## GET /api/events/{id}

**Purpose:** Fetch one event directly for its detail page.

**Authentication:** Requires `Authorization: Bearer <access_token>` for an
existing user. Both regular users and admins can access this endpoint.

**Request:** Positive integer event `id` in the path. No body or query parameters.

```sh
curl 'http://localhost:8000/api/events/1' \
  --header 'Authorization: Bearer <access_token>'
```

**Success - 200 OK:** A single JSON object:

```json
{
  "id": 1,
  "event_code": "CONF-001",
  "name": "Python Conference",
  "venue": "City Hall",
  "category": "conference",
  "starts_at": "2030-06-01T18:00:00+05:30",
  "ticket_price": "19.95",
  "seats_available": 0,
  "revision": "<opaque event revision>"
}
```

Save the `revision` from this response alongside the displayed details. Send it
unchanged in the optional `Event-Revision` header to guard a booking or PUT. It covers
the event ID, all six required details, city when assigned and the optional photo key. Inventory changes alone preserve it.

**Business rules:** Lookup uses the event ID. Past, started, and sold-out events
are included. Prices are decimal strings and start times include a timezone.
Fetching details does not change seat inventory. Booking eligibility is checked
separately by [`POST /api/events/{id}/book`](bookings.md#post-apieventsidbook).

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `404 Not Found` | No event exists with that ID: `{"detail": "Event not found."}` |
| `422 Unprocessable Entity` | Noninteger, zero, or negative ID. Uses the [common validation error format](../API.md#common-errors). |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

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
- Start time must be in the future. The API returns `422` for an elapsed start.

## POST /api/events/{id}/add-seats

**Purpose:** Increase an event's available seats.

**Authentication and authorization:** Requires `Authorization: Bearer <access_token>`
and a current database user with `is_admin: true`. Regular users cannot add seats.
Demotion takes effect on the next request, even with an existing token.

**Request:** `id` is a positive integer event ID. No query parameters.

```json
{
  "seats": 3
}
```

`seats` is required and must be a JSON integer from 1 to 2147483647. Strings,
booleans, fractions, null, zero, negative values, and extra fields are rejected.

**Success - 200 OK:** Returns the updated event using the same fields as
`GET /api/events`. For example, adding 3 seats to an event with 5 available seats
returns `seats_available: 8`. Other event fields remain unchanged.

**Business rules:**

- The submitted count is added to current available seats. Event detail
  [PUT updates](#put-apieventsid) cannot change inventory.
- Available seats plus confirmed tickets plus the requested increase must
  stay at or below 2,147,483,647. This leaves room to restore every confirmed
  ticket on cancellation. Cancelled bookings have already returned their seats.
  An excessive increase returns `409` without changing inventory.
- Sold-out events can receive additional seats. Past events can also receive
  seats; the booking endpoint still rejects events that have started.
- Existing bookings, their totals, and their statuses remain unchanged.
- The event row is locked during the increment, coordinating with booking,
  updates, deletion, and other seat additions to prevent lost inventory changes.
- The increment is committed atomically; a failed transaction leaves inventory
  unchanged.
- Send a fresh `Idempotency-Key` header for each intended action (for example,
  a UUID). Retry with the same key, account, event, operation and JSON body to
  receive the original `200` response, even after later changes. Concurrent
  retries apply the change once. Without this header each POST acts independently.
- Keys accept 1 to 255 visible ASCII characters without spaces. Invalid keys return
  `422`. Reusing a successful key for another event, operation or valid payload
  returns `409`. Failed transactions do not consume keys.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `403 Forbidden` | Authenticated user is not an admin: `{"detail": "Admin access required."}` |
| `404 Not Found` | Event does not exist: `{"detail": "Event not found."}` |
| `409 Conflict` | Resulting inventory is too large: `{"detail": "Available seats would exceed the supported limit."}` |
| `422 Unprocessable Entity` | Invalid/nonpositive event ID, missing/invalid seat count, extra fields, or malformed JSON. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## POST /api/events/{id}/cancel

An administrator can cancel an upcoming event without a request body. The API
returns the event details with `cancelled_at` and zero available seats. Repeating
the request keeps the original cancellation time. Missing events return 404
and events that already started return 409 unless previously cancelled.

Cancellation closes sales, blocks edits and seat additions, and moves all
confirmed bookings to cancelled in the same transaction. Those bookings have
`cancelled_by_event: true`. Earlier customer cancellations remain unchanged.
My bookings shows a notice for affected bookings until the scheduled start.
Original totals remain available for reporting. Cancellation releases active
holds and records [simulated refunds](checkout.md). No money moves or email is sent.

Upcoming lists and dashboard totals exclude cancelled events. Search with
`status=cancelled` to review them or `status=all` to include them in the full list.

## DELETE /api/events/{id}

**Purpose:** Permanently delete an event that has no bookings.

**Authentication and authorization:** Requires `Authorization: Bearer <access_token>`
and a current database user with `is_admin: true`. Regular users cannot delete
events. Demoting an admin takes effect without issuing a new token.

**Request:** `id` is a positive integer in the path. No body or query parameters.

```sh
curl --request DELETE 'http://localhost:8000/api/events/1' \
  --header 'Authorization: Bearer <access_token>'
```

**Success - 204 No Content:** The event is removed from the database and no
response body is returned. It no longer appears in event listings or search.

**Business rules:**

- Any booking prevents deletion, including a cancelled booking. Booking history
  and the event remain unchanged when deletion is rejected.
- PostgreSQL enforces this restriction atomically. The event row is locked
  while deleting, and failed deletes are rolled back.
- Missing events, including events already deleted, return `404`.
- Concurrent deletes of the same event result in one `204` and one `404`.
- Deletion and edits return 409 while tickets are held at checkout.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `403 Forbidden` | Authenticated user is not an admin: `{"detail": "Admin access required."}` |
| `404 Not Found` | No event has the requested ID: `{"detail": "Event not found."}` |
| `409 Conflict` | Event has confirmed or cancelled bookings: `{"detail": "Booking history prevents deletion. Use Cancel event for an active upcoming event."}` |
| `422 Unprocessable Entity` | Invalid/nonpositive path ID. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |

## PUT /api/events/{id}

**Purpose:** Update an existing event's editable fields.

**Authentication and authorization:** Requires `Authorization: Bearer <access_token>`
and a current database user with `is_admin: true`. Demotion takes effect on the
next request, even with an existing token.

**Request:** `id` is a positive integer in the path. No query parameters.
All six detail fields are required: `event_code`, `name`, `venue`, `category`,
`starts_at`, and `ticket_price`. They use the same validation and whitespace
trimming rules as [event creation](#post-apievents). Omitting a detail field
returns `422`. `seats_available` is not accepted in this request.

For `PUT /api/events/1`, the body below is sufficient with admin authentication.
To prevent lost edits, also send `Event-Revision: <revision from GET /api/events/1>`.
Keep the original revision for the lifetime of the draft. Without the header,
the update can replace changes made since the editor loaded the event.

```json
{
  "event_code": "CONF-UPDATED",
  "name": "Updated Python Conference",
  "venue": "New City Hall",
  "category": "conference",
  "starts_at": "2031-06-01T18:00:00+05:30",
  "ticket_price": "29.95"
}
```

**Success - 200 OK:** Returns the updated event using the same fields as the
creation response. The event's `id` stays unchanged; prices are decimal strings.
The response includes the current `seats_available`, although inventory cannot
be written through this endpoint.

**Business rules:**

- The event must already exist. PUT does not create an event for an unknown ID.
- An event may retain its own code. A code used by another event returns `409`;
  uniqueness remains case-sensitive and is enforced by PostgreSQL.
- All detail changes are committed together. A conflicting code rolls back the
  entire update, including changes to price and other details.
- The event row is locked during the update. Concurrent attempts to assign the
  same code to different events cannot both succeed.
- `seats_available` is excluded from updates and is rejected with `422` if sent,
  even if its value matches current inventory. Rejected requests change no fields.
- Inventory is initialized during creation, reduced by booking, restored by
  cancellation, and increased through the dedicated [add-seats operation](#post-apieventsidadd-seats).
  Detail edits preserve those changes, including under concurrent requests.
- For example, an admin loads 10 available seats and a customer then books 2.
  Saving the event's name without a seat field preserves 8 seats. Sending the
  stale `seats_available: 10` returns `422`, preserving both inventory and details.
- Free events and edits to sold-out events are allowed.
- The submitted start must be in the future, including when editing an older event.
- Client-supplied `id`, `is_admin`, and other extra body fields are rejected.

**Client migration:** PUT previously accepted a full creation body including
`seats_available`. Clients must send the six detail fields above and may include a photo.
Keep initial seats in POST creation requests. Use `POST /api/events/{id}/add-seats`
with a positive increment to intentionally add inventory; do not copy the whole
GET response into PUT. This change requires no database migration.

When supplied, the server compares the revision with the locked event before saving.
On conflict, keep the draft, fetch the latest details and reconcile the changes.
Automatically retrying the old draft with a fresh revision can lose edits.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `403 Forbidden` | Authenticated user is not an admin: `{"detail": "Admin access required."}` |
| `404 Not Found` | No event has the requested ID: `{"detail": "Event not found."}` |
| `412 Precondition Failed` | The event changed since the editor loaded it. |
| `409 Conflict` | Another event uses the requested code: `{"detail": "Event code already exists."}` |
| `422 Unprocessable Entity` | Invalid/nonpositive path ID, missing/invalid body fields, extra fields, or malformed JSON. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |
