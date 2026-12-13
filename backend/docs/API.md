# API reference

Local base URL: `http://localhost:8000`. Interactive documentation: `/docs`.
Send request bodies as JSON with `Content-Type: application/json`.

Documentation is grouped by feature. Each endpoint describes its request,
authentication requirements, responses, and business rules.

| Feature | Endpoint | Access |
| --- | --- | --- |
| [Health](api/health.md) | `GET /health` | Public |
| [Authentication](api/auth.md#post-apiauthregister) | `POST /api/auth/register` | Public |
| [Authentication](api/auth.md#post-apiauthlogin) | `POST /api/auth/login` | Public |
| [Current account](api/auth.md#get-apiauthme) | `GET /api/auth/me` | Authenticated bearer token |
| [Events](api/events.md#post-apievents) | `POST /api/events` | Admin bearer token |
| [Events](api/events.md#get-apievents) | `GET /api/events` | Authenticated bearer token |
| [Event search](api/events.md#get-apieventssearch) | `GET /api/events/search` | Authenticated bearer token |
| [Event detail](api/events.md#get-apieventsid) | `GET /api/events/{id}` | Authenticated bearer token |
| [Event updates](api/events.md#put-apieventsid) | `PUT /api/events/{id}` | Admin bearer token |
| [Event deletion](api/events.md#delete-apieventsid) | `DELETE /api/events/{id}` | Admin bearer token |
| [Event booking](api/bookings.md#post-apieventsidbook) | `POST /api/events/{id}/book` | Authenticated bearer token |
| [Add event seats](api/events.md#post-apieventsidadd-seats) | `POST /api/events/{id}/add-seats` | Admin bearer token |
| [Own bookings](api/bookings.md#get-apibookingsme) | `GET /api/bookings/me` | Authenticated bearer token |
| [Booking confirmation](api/bookings.md#get-apibookingsid) | `GET /api/bookings/{id}` | Booking owner bearer token |
| [Cancel booking](api/bookings.md#post-apibookingsidcancel) | `POST /api/bookings/{id}/cancel` | Booking owner bearer token |
| [Event bookings](api/bookings.md#get-apiadmineventsidbookings) | `GET /api/admin/events/{id}/bookings` | Admin bearer token |
| [Event summary](api/events.md#get-apiadmineventsidsummary) | `GET /api/admin/events/{id}/summary` | Admin bearer token |

Add future endpoints to their feature file and this index.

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
