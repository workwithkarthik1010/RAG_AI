-- Security hardening: database-backed JWT revocation and atomic fixed-window rate limits.
-- Additive and reversible. Existing customer records are preserved.

CREATE TABLE IF NOT EXISTS rag_ai_revoked_jwt (
    id SERIAL PRIMARY KEY,
    jti VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMP NOT NULL,
    revoked_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
);

CREATE INDEX IF NOT EXISTS ix_rag_ai_revoked_jwt_expires
    ON rag_ai_revoked_jwt (expires_at);

CREATE TABLE IF NOT EXISTS rag_ai_rate_limit_counters (
    id SERIAL PRIMARY KEY,
    counter_key VARCHAR(255) NOT NULL UNIQUE,
    request_count INTEGER NOT NULL DEFAULT 1,
    expires_at TIMESTAMP NOT NULL,
    CONSTRAINT ck_rag_ai_rate_limit_count CHECK (request_count >= 0)
);

CREATE INDEX IF NOT EXISTS ix_rag_ai_rate_limit_counters_expiry
    ON rag_ai_rate_limit_counters (expires_at);

CREATE TABLE IF NOT EXISTS rag_ai_password_reset_otps (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL UNIQUE,
    otp_hash VARCHAR(64) NOT NULL,
    reset_token_hash VARCHAR(64),
    expires_at TIMESTAMP NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    CONSTRAINT fk_password_reset_otp_user
        FOREIGN KEY (user_id) REFERENCES rag_ai_users(id) ON DELETE CASCADE,
    CONSTRAINT ck_password_reset_attempts CHECK (attempts >= 0)
);

CREATE INDEX IF NOT EXISTS ix_rag_ai_password_reset_otps_expiry
    ON rag_ai_password_reset_otps (expires_at);
