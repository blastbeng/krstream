-- Authentication for every client that watches: an account, proved with a password or an API key.
--
-- The service no longer trusts an address: a Kodi box on the LAN authenticates like any other
-- caller. Passwords are stored as PBKDF2-HMAC-SHA256 hashes, API keys as SHA-256 digests; neither
-- value can be read back out of this file. A new account waits for an administrator's approval
-- before either credential is accepted.
--
-- username_key is the folded form (lowercase) used for the unique lookup, so "Blast" and "blast"
-- cannot become two accounts. The API key is optional per user and may be rotated at any time.

CREATE TABLE IF NOT EXISTS users (
    id                   INTEGER PRIMARY KEY,
    username             TEXT    NOT NULL,
    username_key         TEXT    NOT NULL UNIQUE,
    password_hash        TEXT    NOT NULL,
    role                 TEXT    NOT NULL DEFAULT 'user',
    approved             INTEGER NOT NULL DEFAULT 0,
    enabled              INTEGER NOT NULL DEFAULT 1,
    wants_api_key        INTEGER NOT NULL DEFAULT 0,
    api_key_hash         TEXT    UNIQUE,
    api_key_prefix       TEXT,
    api_key_created_at   TEXT,
    api_key_last_used_at TEXT,
    created_at           TEXT    NOT NULL,
    approved_at          TEXT,
    last_login_at        TEXT
);

CREATE INDEX IF NOT EXISTS users_approved_idx ON users (approved, enabled);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT    PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at TEXT    NOT NULL,
    expires_at TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id);
CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions (expires_at);
