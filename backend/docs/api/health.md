# Health API

[API index](../API.md) ? [Common errors](../API.md#common-errors)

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
