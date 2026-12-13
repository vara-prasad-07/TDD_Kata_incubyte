CREATE INDEX IF NOT EXISTS ix_events_start_id ON events (starts_at, id);
CREATE INDEX IF NOT EXISTS ix_bookings_owner_date_id ON bookings (user_id, booked_at, id);
CREATE INDEX IF NOT EXISTS ix_bookings_event_date_id ON bookings (event_id, booked_at, id);
