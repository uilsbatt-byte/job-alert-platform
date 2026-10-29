-- Runs once, when the PostgreSQL data directory is first created.

CREATE TABLE IF NOT EXISTS listings (
    id           TEXT PRIMARY KEY,
    source       TEXT NOT NULL DEFAULT 'unknown',
    title        TEXT NOT NULL,
    company      TEXT NOT NULL DEFAULT '',
    location     TEXT NOT NULL DEFAULT '',
    hourly_wage  INTEGER,
    url          TEXT NOT NULL DEFAULT '',
    description  TEXT NOT NULL DEFAULT '',
    first_seen   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS matches (
    id          SERIAL PRIMARY KEY,
    listing_id  TEXT NOT NULL UNIQUE REFERENCES listings(id),
    notified    BOOLEAN NOT NULL DEFAULT FALSE,
    matched_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A single row holding the current filter configuration.
CREATE TABLE IF NOT EXISTS filters (
    id      INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    config  JSONB NOT NULL
);

INSERT INTO filters (id, config) VALUES (
    1,
    '{"include_any": ["english", "foreigner", "영어", "외국인"],
      "exclude": ["경력자", "experienced only"],
      "regions": [],
      "min_hourly_wage": 10000}'
) ON CONFLICT (id) DO NOTHING;
