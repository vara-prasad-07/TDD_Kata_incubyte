-- Support the maximum event price multiplied by the maximum ticket count.
BEGIN;
ALTER TABLE bookings ALTER COLUMN total_price TYPE NUMERIC(22, 2);
COMMIT;
