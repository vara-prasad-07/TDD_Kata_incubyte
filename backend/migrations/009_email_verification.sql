-- Mark only accounts that predate this column as trusted. Re-running the
-- migration must never verify a new account that is still awaiting a code.
ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified_at timestamptz DEFAULT CURRENT_TIMESTAMP;
ALTER TABLE users ALTER COLUMN email_verified_at DROP DEFAULT;

CREATE TABLE IF NOT EXISTS email_verifications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose VARCHAR(12) NOT NULL CHECK (purpose IN ('signup','reset')),
    code_hash VARCHAR(64) NOT NULL,
    grant_hash VARCHAR(64),
    session_version INTEGER NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_email_user_time ON email_verifications(user_id,created_at);
CREATE INDEX IF NOT EXISTS ix_email_source_time ON email_verifications(source_hash,created_at);
