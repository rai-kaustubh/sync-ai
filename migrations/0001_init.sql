CREATE TABLE companies (
    id text PRIMARY KEY
);

-- Only the sha256 of a bearer token is stored. role: feed | operations | finance
CREATE TABLE credentials (
    token_hash bytea PRIMARY KEY,
    identity   text NOT NULL UNIQUE,
    company    text NOT NULL REFERENCES companies(id),
    role       text NOT NULL CHECK (role IN ('feed', 'operations', 'finance')),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Every accepted event (applied / stale / duplicate_revision). 409s are not recorded.
CREATE TABLE events (
    company       text   NOT NULL REFERENCES companies(id),
    event_id      text   NOT NULL,
    payload_hash  bytea  NOT NULL,  -- sha256 of canonical JSON of the whole event
    document_id   text   NOT NULL,
    revision      bigint NOT NULL,
    status        text   NOT NULL CHECK (status IN ('applied', 'stale', 'duplicate_revision')),
    received_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company, event_id)
);

-- Every distinct (document, revision) ever seen, even stale ones, with its business-field hash.
CREATE TABLE document_revisions (
    company       text   NOT NULL REFERENCES companies(id),
    document_id   text   NOT NULL,
    revision      bigint NOT NULL,
    business_hash bytea  NOT NULL,
    event_id      text   NOT NULL,
    PRIMARY KEY (company, document_id, revision)
);

-- Current state: the highest revision seen. A withdraw row is the tombstone.
CREATE TABLE documents (
    company      text   NOT NULL REFERENCES companies(id),
    document_id  text   NOT NULL,
    revision     bigint NOT NULL,
    operation    text   NOT NULL CHECK (operation IN ('upsert', 'withdraw')),
    supplier     text,
    supplier_key text,   -- trimmed + casefolded, for exact matching
    visibility   text CHECK (visibility IN ('operations', 'finance')),
    excerpt      text,
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company, document_id),
    CHECK (
        (operation = 'upsert'  AND supplier IS NOT NULL AND visibility IS NOT NULL AND excerpt IS NOT NULL)
     OR (operation = 'withdraw' AND supplier IS NULL AND visibility IS NULL AND excerpt IS NULL)
    )
);

CREATE INDEX documents_supplier_idx ON documents (company, supplier_key) WHERE operation = 'upsert';
