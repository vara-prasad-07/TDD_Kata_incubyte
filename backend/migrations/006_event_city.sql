ALTER TABLE events ADD COLUMN IF NOT EXISTS city VARCHAR(100);
CREATE INDEX IF NOT EXISTS ix_events_city_start_id ON events (lower(city), starts_at, id);
