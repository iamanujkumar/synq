CREATE TABLE companies (
    id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug text NOT NULL UNIQUE
);

-- Only a SHA-256 hash of each token is stored, never the token.
CREATE TABLE credentials (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id bigint NOT NULL REFERENCES companies (id),
    role       text NOT NULL CHECK (role IN ('feed', 'operations', 'finance')),
    token_hash text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz
);

-- Append-only history of every accepted event.
CREATE TABLE events (
    company_id  bigint NOT NULL REFERENCES companies (id),
    event_id    text   NOT NULL CHECK (event_id <> ''),
    document_id text   NOT NULL CHECK (document_id <> ''),
    revision    bigint NOT NULL CHECK (revision > 0),
    operation   text   NOT NULL,
    supplier    text,
    visibility  text,
    excerpt     text,
    outcome     text NOT NULL CHECK (outcome IN ('applied', 'stale', 'duplicate_revision')),
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, event_id),
    CONSTRAINT events_fields_match_operation CHECK (
        (operation = 'upsert' AND supplier IS NOT NULL AND excerpt IS NOT NULL
            AND visibility IS NOT NULL AND visibility IN ('operations', 'finance'))
        OR
        (operation = 'withdraw' AND supplier IS NULL AND excerpt IS NULL AND visibility IS NULL)
    )
);

-- One original event per revision. Duplicates are recorded but excluded here.
CREATE UNIQUE INDEX events_one_original_per_revision
    ON events (company_id, document_id, revision)
    WHERE outcome <> 'duplicate_revision';

-- Latest state only: one row per document. A withdrawal keeps its row as a
-- marker, so a late event cannot bring the document back.
CREATE TABLE documents (
    company_id   bigint  NOT NULL REFERENCES companies (id),
    document_id  text    NOT NULL,
    revision     bigint  NOT NULL CHECK (revision > 0),
    withdrawn    boolean NOT NULL,
    supplier     text,
    supplier_key text,   -- trimmed, case-folded supplier, used for matching
    visibility   text,
    excerpt      text,
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, document_id),
    CONSTRAINT documents_fields_match_state CHECK (
        (withdrawn AND supplier IS NULL AND supplier_key IS NULL
            AND visibility IS NULL AND excerpt IS NULL)
        OR
        (NOT withdrawn AND supplier IS NOT NULL AND supplier_key IS NOT NULL AND excerpt IS NOT NULL
            AND visibility IS NOT NULL AND visibility IN ('operations', 'finance'))
    )
);

CREATE INDEX documents_by_supplier ON documents (company_id, supplier_key) WHERE NOT withdrawn;
