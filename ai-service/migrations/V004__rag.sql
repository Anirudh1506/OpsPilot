CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE ai.documents (
    id           text PRIMARY KEY,             -- stable source id, e.g. "runbook/db-connection-exhaustion"
    doc_type     text        NOT NULL CHECK (doc_type IN ('runbook','service_doc','architecture','incident_report')),
    title        text        NOT NULL,
    services     text[]      NOT NULL DEFAULT '{}',
    path         text        NOT NULL,
    version      text        NOT NULL,
    content_hash text        NOT NULL,
    metadata     jsonb       NOT NULL DEFAULT '{}',
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- One row per chunk per embedding model: vectors from different models are never compared.
CREATE TABLE ai.chunks (
    id              text PRIMARY KEY,          -- "<document id>#<ordinal>@<model>"
    document_id     text        NOT NULL REFERENCES ai.documents (id) ON DELETE CASCADE,
    ordinal         integer     NOT NULL,
    section         text        NOT NULL,
    content         text        NOT NULL,
    embedding_model text        NOT NULL,
    embedding       vector(1024) NOT NULL,
    tsv             tsvector GENERATED ALWAYS AS (to_tsvector('english', section || ' ' || content)) STORED
);
CREATE INDEX chunks_document ON ai.chunks (document_id);
CREATE INDEX chunks_tsv ON ai.chunks USING gin (tsv);
CREATE INDEX chunks_embedding ON ai.chunks USING hnsw (embedding vector_cosine_ops);
