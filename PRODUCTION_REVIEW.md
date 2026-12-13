# Production readiness review

Reviewed commit `5681c15` on 13 December 2026. The [CI run](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/runs/49112576127) passed. The configured local application database is behind the code. Verify the deployed database separately before releasing.

## Release blockers and reproduced failures

| Priority | Evidence | Recommended change and regression test |
| --- | --- | --- |
| P0 | The local database lacks `idempotency_results`. I reproduced HTTP 500 on both keyed POSTs in an isolated schema with the same gap. Both web forms send keys. [Inventory service](backend/app/services/idempotency.py#L16) | Apply [002](backend/migrations/002_idempotency_results.sql) before enabling these clients. Exercise both operations twice with the same key after upgrading an old schema. Verify one inventory change. |
| P0 | Local `bookings.total_price` is NUMERIC(18,2). A supported maximum booking returned 500 on that type. The model expects NUMERIC(22,2). [Booking model](backend/app/models/booking.py) | Apply [001](backend/migrations/001_widen_booking_total.sql) before 002. Verify old totals survive and the maximum total reads back as 21474836469978525163.53. Plan for the ALTER TABLE lock. |
| P1 | Chromium removed the checkout after quantity `1.0` or `1e1`. [Validation](frontend/src/Explore.jsx#L419) converts to Number, then [total](frontend/src/events.js#L3) passes the original string to BigInt. | Parse once. Use the validated integer for display and submission. If only digits are allowed, reject other forms inline. Cover both strings, empty input, fractions and the maximum count in browser tests. |
| P1 | A customer reads a price of 10, an admin updates it to 20, and two tickets book for 40. [BookingRequest](backend/app/schemas/booking.py#L12) only carries tickets. [Booking logic](backend/app/services/booking.py#L72) correctly uses the current price, but the customer has no opportunity to reconfirm. | Add a details revision to event reads and the booking request. Compare under the event lock and return 409 on change. Refresh and ask for confirmation. Replay an already completed key before checking the revision. Test price, time and venue changes. |
| P1 | A second admin saved an older form with only a venue change and reverted a price from 20 to 10. The [PUT handler's service](backend/app/services/event.py#L126) locks and then replaces all details. | Require the revision on edits or use ETag and If-Match with 412. Exercise two editors reading the same revision. A rejected write must preserve the first edit. Keep inventory updates independent. |
| P2 | A full booking of 2,147,483,647 seats followed by adding one seat made a valid pre-start cancellation return 409. [Add seats](backend/app/services/event.py#L141) checks available seats alone. [Cancellation](backend/app/services/booking.py#L92) cannot restore all tickets. | Enforce a capacity bound on available plus confirmed seats when increasing inventory. Check under the event lock. Test the boundary with simultaneous cancellation and addition. This is reachable only at extreme counts. |

## Operational checks

I inspected local metadata in a read-only transaction. I reproduced the schema gaps in a disposable PostgreSQL test schema, ran the migration SQL there under test transaction control, and obtained 201 for booking and 200 for seat addition. The existing [health endpoint](backend/main.py#L30) returned 200 even with both gaps. [Test setup](backend/tests/conftest.py#L34) creates current tables directly, so a passing suite cannot establish upgrade compatibility.

Run these read-only checks against the intended deployment database using the application's schema search path. Expect a visible idempotency table and precision 22 with scale 2.

```sql
SELECT to_regclass('idempotency_results') AS results_table;
SELECT numeric_precision, numeric_scale
FROM information_schema.columns
WHERE table_schema = current_schema()
  AND table_name = 'bookings' AND column_name = 'total_price';
```

Keep the existing liveness check. Add **GET /ready** with a bounded database check and a required migration version check. Return 503 when the instance cannot serve traffic. Add a CI job that populates a prior schema, runs the actual SQL files in order, checks preserved data, and exercises the upgraded API. Include a browser job against the built app with the same API routing as deployment. The current [browser test](backend/tests/irl_check.py) runs separately and logs page errors. Make unexpected errors fail that job.

## Other risks from code review

These are design risks. Frequency and impact under production traffic have not been measured.

- **Retries after navigation.** [useInventoryPost](frontend/src/api.jsx#L86) keeps pending keys in a component ref. Timeout followed by reload, navigation or sign-in can produce a fresh key. Preserve unresolved actions per authenticated account and tab until reconciled. Distinguish an explicit new purchase from retrying an uncertain result. The optional header leaves older clients unprotected. Define a retry window before introducing any cleanup of stored responses.
- **History and search growth.** [My bookings](frontend/src/Bookings.jsx#L136) loads every user booking and the entire event catalog, even for one booking. [Admin views](frontend/src/Workspace.jsx#L387) also fetch the full catalog. Add bounded pagination and event summaries to booking history. Coordinate the client rollout because consumers expect arrays. Compute dashboard totals server-side before paginating the underlying event list. Check realistic query plans before adding composite indexes such as bookings(user_id, booked_at DESC, id DESC).
- **Report consistency.** [Admin booking rows and count](backend/app/services/booking.py#L43) use separate queries. A booking or cancellation between reads can produce inconsistent totals. Use a common snapshot when an exact report is required. Test concurrent inserts and filtering, including an empty last page.
- **Schedule changes.** Confirmations and cancellation eligibility use the current event. Moving the event into the past can immediately close cancellation, and moving it forward can reopen it. Decide which edits are allowed once tickets exist. Preserve schedule history if original terms must be shown.
- **Partial signup.** [Signup](frontend/src/App.jsx#L139) registers and then logs in separately. If login fails after registration, another signup can return an email conflict. Show a sign-in recovery path after a successful registration.
- **Deployment assumptions.** Verify HTTPS, same-origin /api forwarding and SPA fallback on a direct receipt URL. [Vite](frontend/vite.config.js) supplies a development proxy. The deployment must supply its own routing. Exercise the 15-second client timeout with database lock waits and verify retry behavior.

## API and schema decisions

All 11 required method/path combinations from the assessment exist in OpenAPI. They cover registration, login, event creation/list/search/update/delete, booking, adding seats, personal history and cancellation. Current-user lookup, event detail, booking detail, admin summary, admin booking list and health are also present.

| Contract | Decision |
| --- | --- |
| New endpoint | Prioritize GET /ready. Consider GET /api/admin/dashboard only when server-side aggregate metrics are needed. |
| Existing endpoints | Prefer revisions on event edits and bookings, page options on event lists/search and personal history, and an event summary in history. No separate booking or seat retry endpoint is needed. |
| Search | A misspelled min_prce parameter returned 200 with unfiltered results. [EventSearch](backend/app/schemas/event.py#L36) ignores unknown fields. Consider a documented 422 for unknown filters and coordinate clients before enforcing it. |
| Price serialization | Creating an event with 1.2300 returned "1.2300" and a subsequent GET returned "1.23". Normalize to two decimal places in responses before sharing the [cents parser](frontend/src/events.js#L1) across views. Current checkout uses GET. |
| Database constraints | Local metadata showed timezone-aware timestamps, expected text lengths, unique email and event code indexes, restrictive booking foreign keys and booking status checks. Preserve those guarantees during migrations. |
| Idempotency | The composite primary key is per account and key. The request binds action, event and quantity. Responses remain stored indefinitely. The nullable response supports an in-transaction claim. Monitor growth and ensure no incomplete claims commit. |

## Scope and assessment notes

This review used repository code, OpenAPI, the supplied assessment, local schema metadata, disposable PostgreSQL scenarios and Chromium with mocked API responses against the built frontend. It did not inspect deployed infrastructure, production logs, production data or sustained load. No application database changes were made.

The assessment also requests AI co-authorship and visible TDD history. My pushed commit `5681c15` omitted the co-author trailer and combined the tests and implementation. Preserve the published history unless a rewrite is explicitly agreed. Include attribution and separate red, green and refactor commits for subsequent fixes.
