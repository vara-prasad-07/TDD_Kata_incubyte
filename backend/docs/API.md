# API reference

Local base URL: `http://localhost:8000`. Interactive documentation: `/docs`.
Send request bodies as JSON with `Content-Type: application/json`.

Documentation is grouped by feature. Each endpoint describes its request,
authentication requirements, responses, and business rules.

| Feature | Endpoint | Access |
| --- | --- | --- |
| [Health](api/health.md) | `GET /health` | Public |
| [Readiness](api/health.md#get-apiready) | `GET /api/ready` | Public |
| [Email verification setting](api/auth.md#get-apiauthoptions) | `GET /api/auth/options` | Public |
| [Authentication](api/auth.md#post-apiauthregister) | `POST /api/auth/register` | Public |
| [Authentication](api/auth.md#post-apiauthlogin) | `POST /api/auth/login` | Public |
| [Signup code](api/auth.md#email-verification-and-recovery) | `POST /api/auth/verify-email`, `POST /api/auth/resend-code` | Public |
| [Recovery](api/auth.md#email-verification-and-recovery) | `POST /api/auth/forgot-password`, `POST /api/auth/verify-reset-code`, `POST /api/auth/reset-password` | Public |
| [Current account](api/auth.md#get-apiauthme) | `GET /api/auth/me` | Authenticated bearer token |
| [Events](api/events.md#post-apievents) | `POST /api/events` | Admin bearer token |
| [Events](api/events.md#get-apievents) | `GET /api/events` | Authenticated bearer token |
| [Upcoming categories](api/events.md#get-apieventscategories) | `GET /api/events/categories` | Authenticated bearer token |
| [Dashboard](api/events.md#get-apiadmineventsdashboard) | `GET /api/admin/events/dashboard` | Admin bearer token |
| [Event search](api/events.md#get-apieventssearch) | `GET /api/events/search` | Authenticated bearer token |
| [Event detail](api/events.md#get-apieventsid) | `GET /api/events/{id}` | Authenticated bearer token |
| [Event updates](api/events.md#put-apieventsid) | `PUT /api/events/{id}` | Admin bearer token |
| [Event deletion](api/events.md#delete-apieventsid) | `DELETE /api/events/{id}` | Admin bearer token |
| [Reserve tickets](api/checkout.md) | `POST /api/events/{id}/reserve` | Authenticated bearer token |
| [Read checkout](api/checkout.md) | `GET /api/checkout/{id}` | Hold owner |
| [Simulate payment](api/checkout.md) | `POST /api/checkout/{id}/pay` | Hold owner |
| [Release seats](api/checkout.md) | `POST /api/checkout/{id}/cancel` | Hold owner |
| [Cancel event](api/events.md#post-apieventsidcancel) | `POST /api/events/{id}/cancel` | Admin bearer token |
| [Event booking](api/bookings.md#post-apieventsidbook) | `POST /api/events/{id}/book` | Authenticated bearer token |
| [Add event seats](api/events.md#post-apieventsidadd-seats) | `POST /api/events/{id}/add-seats` | Admin bearer token |
| [Own bookings](api/bookings.md#get-apibookingsme) | `GET /api/bookings/me` | Authenticated bearer token |
| [Booking confirmation](api/bookings.md#get-apibookingsid) | `GET /api/bookings/{id}` | Booking owner bearer token |
| [Cancel booking](api/bookings.md#post-apibookingsidcancel) | `POST /api/bookings/{id}/cancel` | Booking owner bearer token |
| [Event bookings](api/bookings.md#get-apiadmineventsidbookings) | `GET /api/admin/events/{id}/bookings` | Admin bearer token |
| [Event summary](api/events.md#get-apiadmineventsidsummary) | `GET /api/admin/events/{id}/summary` | Admin bearer token |

## Pagination

For `/api/events`, `/api/events/search` and `/api/bookings/me`, supply
`?page=1&page_size=20` to receive `items`, `page`, `page_size` and `total`.
Page numbers start at 1 and cannot exceed 2147483647. The default page size
is 20, with a maximum of 100. Invalid bounds return 422. The existing admin
event booking endpoint always uses this page format.

**Client upgrade:** Without paging parameters, the three list routes retain
the array shape but return at most the first 20 matches. History with a
`group` always returns a page. Update clients that previously fetched all
records to advance until `page * page_size >= total`.

Filtering and ordering happen before paging. Out-of-range pages have empty
items and the actual filtered total. Totals and rows use the same database
snapshot per request. Later requests can reflect new bookings and other changes.
Exact counts still process matching rows, and very deep pages can cost more
because PostgreSQL skips earlier matches.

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
