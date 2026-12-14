-- Banyan Memory: a tree (parent_id) of trunk -> branch -> twig -> leaf nodes, plus cross-links (memory_links).
CREATE TABLE ai.memory_nodes (
    id               uuid PRIMARY KEY,
    organization_id  uuid        NOT NULL,
    parent_id        uuid        REFERENCES ai.memory_nodes (id),
    level            text        NOT NULL CHECK (level IN ('trunk','branch','twig','leaf')),
    memory_type      text        NOT NULL CHECK (memory_type IN ('structural','episodic','semantic','procedural')),
    key              text        NOT NULL,            -- e.g. "service:order-service", "category:deployment_regression"
    title            text        NOT NULL,
    content          text        NOT NULL,
    services         text[]      NOT NULL DEFAULT '{}',
    category         text,
    status           text        NOT NULL CHECK (status IN ('new_growth','consolidated','archived')),
    verified         boolean     NOT NULL DEFAULT false,
    confidence       real        NOT NULL DEFAULT 0.5,
    version          integer     NOT NULL DEFAULT 1,
    provenance       jsonb       NOT NULL DEFAULT '{}',  -- investigation ids, evidence ids, who verified
    embedding_model  text        NOT NULL,
    embedding        vector(1024) NOT NULL,
    access_count     integer     NOT NULL DEFAULT 0,
    last_accessed_at timestamptz,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, key, version)
);
CREATE INDEX memory_nodes_org_status ON ai.memory_nodes (organization_id, status);
CREATE INDEX memory_nodes_parent ON ai.memory_nodes (parent_id);

CREATE TABLE ai.memory_links (
    organization_id uuid NOT NULL,
    source_id       uuid NOT NULL REFERENCES ai.memory_nodes (id),
    target_id       uuid NOT NULL REFERENCES ai.memory_nodes (id),
    relation        text NOT NULL,   -- depends_on, caused_by, similar_to, resolved_by, derived_from
    weight          real NOT NULL DEFAULT 1.0,
    PRIMARY KEY (source_id, target_id, relation)
);
