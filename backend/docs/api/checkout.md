# Timed checkout

All routes require a bearer token. Payments and refunds are simulations. Never
send card numbers, UPI IDs, passwords or bank details. The app uses the existing
USD ticket prices and calculates the total on the server.

## Reserve seats

Call `POST /api/events/{id}/reserve` with `{"tickets":2}`. Send the event detail's
`Event-Revision` header and a fresh `Idempotency-Key` for the attempt. Reuse the
same key and body after a lost response. The 201 response contains the hold
`id`, `tickets`, `total_price` and `expires_at`. Replays keep the original deadline.
Sales close at the earlier of five minutes from reservation or the event start.
Stale revisions, closed events and insufficient inventory return 409.

## Resume or release

`GET /api/checkout/{id}` returns the hold with the event, server time, booking ID
and status (`active`, `expired`, `cancelled` or `paid`). The checkout page derives
its timer from the two timestamps. Other accounts receive 404.

`POST /api/checkout/{id}/cancel` releases an active hold immediately. Once paid,
use the booking cancellation endpoint instead. Closing the browser leaves the
hold active until its deadline.

## Pay

`POST /api/checkout/{id}/pay` accepts `{"method":"upi"}`. Other methods are
`card`, `bank` and `wallet`. Add `"decline":true` to simulate a decline (402).
A decline leaves the original hold available for another attempt. Expired and
cancelled holds return 409. A successful request returns `{"booking_id":123}`.
Repeating the request returns the same booking ID.

## Inventory and reporting

Inventory writers lock the event row before checking current holds. The stored
seat count includes held seats. Availability subtracts active holds on each
query using PostgreSQL time, so expiry requires no scheduled job. Payment
deducts the tickets once, links the booking to the reservation and creates a
payment record in one transaction.

Active holds prevent event edits and deletion. Event cancellation terminates
holds and refunds paid bookings. Individual booking cancellation also records a
simulated refund. Receipts show the payment reference. Admin summaries include
held tickets, outstanding paid amounts and refunded amounts when present.

The older direct booking endpoint remains available for existing clients. It
respects holds but creates no payment record. The web app uses timed checkout.
