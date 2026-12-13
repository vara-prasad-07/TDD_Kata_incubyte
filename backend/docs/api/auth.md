# Authentication API

[API index](../API.md) ? [Common errors](../API.md#common-errors)

[Register](#post-apiauthregister) ? [Login](#post-apiauthlogin)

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
| `422 Unprocessable Entity` | Missing/invalid fields, extra fields, or malformed JSON. See [common errors](../API.md#common-errors). |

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

## GET /api/auth/me

**Purpose:** Return the current user's identity and admin role for account and
navigation screens.

**Authentication:** Requires `Authorization: Bearer <access_token>` for an
existing user. Both regular users and admins can access their own account.

**Request:** No body or supported query parameters. The token identifies the
account; query parameters such as `user_id` or `is_admin` cannot select another
user or override the role.

```sh
curl 'http://localhost:8000/api/auth/me' \
  --header 'Authorization: Bearer <access_token>'
```

**Success - 200 OK:** Exactly these three fields:

```json
{
  "id": 1,
  "email": "guest@example.com",
  "is_admin": false
}
```

Successful responses include `Cache-Control: no-store` and `Pragma: no-cache`.

**Business rules:**

- The user and current `is_admin` value are read from the database on every
  request. Promotion, demotion, and email changes appear with the same valid token.
- A token belonging to a deleted account returns `401`.
- Passwords, password hashes, tokens, and creation timestamps are not returned.
- Reading account details does not modify the account or issue a new token.
- Navigation may use `is_admin` to show admin controls; protected endpoints
  continue to enforce their own authorization checks on every request.

**Errors:**

| Status | Reason / response |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, or expired token, or deleted user: `{"detail": "Invalid or expired authentication token."}`. Includes `WWW-Authenticate: Bearer`. |
| `503 Service Unavailable` | Missing/invalid JWT configuration: `{"detail": "Authentication is not configured."}` |


## Signed-in password changes

Both customers and administrators can change their own password. Send the
current bearer token with each request. Never put credentials in the URL.

1. `POST /api/auth/password/verify` accepts `current_password` and returns
   `204` on success. This step lets the profile show the new password fields.
2. `PUT /api/auth/password` requires `current_password`, `new_password` and
   `confirm_password`. The server independently verifies the current password.
   The new password must match its confirmation, differ from the old password
   and contain 6 to 128 characters. Spaces and case are preserved.
3. A successful update returns `200` with the same token fields as login.
   Replace the active bearer token with the returned token. Previous tokens
   fail on their next authenticated request. The API stores the new hash and
   increments the account session version in one transaction.

An incorrect current password returns `400`. Invalid or expired tokens return
`401`. Invalid fields and mismatched passwords return `422`. There is no
email-based recovery step in this authenticated flow.
