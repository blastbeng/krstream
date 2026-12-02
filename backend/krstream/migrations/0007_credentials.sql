-- Client credentials a lane discovered or was handed by the operator. Values live only here, in the
-- on-host SQLite file, with the provenance and the instant they were last proved against the
-- provider: the same treatment a discovered hostname gets.
CREATE TABLE IF NOT EXISTS credentials (
    source TEXT NOT NULL,
    name TEXT NOT NULL,
    value TEXT NOT NULL,
    provenance TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    expires_at TEXT,
    PRIMARY KEY (source, name)
);
