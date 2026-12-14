CREATE TABLE IF NOT EXISTS reservations (
    id SERIAL PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    tickets INTEGER NOT NULL,
    total_price NUMERIC(22,2) NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    cancelled BOOLEAN NOT NULL DEFAULT false,
    booking_id INTEGER UNIQUE REFERENCES bookings(id),
    CHECK (tickets > 0 AND total_price >= 0)
);
CREATE INDEX IF NOT EXISTS ix_hold_event_expiry ON reservations(event_id, expires_at);
CREATE TABLE IF NOT EXISTS payments (
    booking_id INTEGER PRIMARY KEY REFERENCES bookings(id),
    reference VARCHAR(32) NOT NULL UNIQUE,
    method VARCHAR(20) NOT NULL,
    amount NUMERIC(22,2) NOT NULL CHECK (amount >= 0),
    status VARCHAR(10) NOT NULL CHECK (status IN ('paid','refunded')),
    paid_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    refunded_at TIMESTAMPTZ
);
