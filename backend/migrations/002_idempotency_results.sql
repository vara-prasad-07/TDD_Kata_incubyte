CREATE TABLE IF NOT EXISTS idempotency_results (
    user_id INTEGER REFERENCES users(id),
    key VARCHAR(255),
    request JSONB NOT NULL,
    response JSONB,
    PRIMARY KEY (user_id, key)
);
