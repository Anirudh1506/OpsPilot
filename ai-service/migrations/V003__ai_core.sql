CREATE SCHEMA IF NOT EXISTS ai;

-- Investigation runs. progress is the UI snapshot (hypotheses, evidence, events, usage, report);
-- the authoritative graph state lives in LangGraph checkpoints (ai.checkpoint* tables).
CREATE TABLE ai.investigations (
    id                uuid PRIMARY KEY,
    organization_id   uuid        NOT NULL,
    incident_id       uuid        NOT NULL,
    status            text        NOT NULL CHECK (status IN ('QUEUED','RUNNING','AWAITING_APPROVAL','COMPLETED','FAILED','CANCELLED')),
    provider          text        NOT NULL,
    token_budget      integer     NOT NULL CHECK (token_budget > 0),
    request           jsonb       NOT NULL,
    progress          jsonb       NOT NULL DEFAULT '{}',
    completion_reason text,
    error             text,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX investigations_org_incident ON ai.investigations (organization_id, incident_id);

CREATE TABLE ai.llm_calls (
    id               uuid PRIMARY KEY,
    investigation_id uuid        NOT NULL REFERENCES ai.investigations (id),
    step             text        NOT NULL,
    provider         text        NOT NULL,
    model            text        NOT NULL,
    prompt_version   text        NOT NULL,
    input_tokens     integer     NOT NULL,
    output_tokens    integer     NOT NULL,
    usage_source     text        NOT NULL CHECK (usage_source IN ('provider','estimate')),
    latency_ms       integer     NOT NULL,
    status           text        NOT NULL,
    error            text,
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX llm_calls_investigation ON ai.llm_calls (investigation_id);

CREATE TABLE ai.tool_executions (
    id               uuid PRIMARY KEY,
    investigation_id uuid        NOT NULL REFERENCES ai.investigations (id),
    tool             text        NOT NULL,
    transport        text        NOT NULL,
    arguments        jsonb       NOT NULL,
    status           text        NOT NULL CHECK (status IN ('ok','error','rejected','timeout')),
    latency_ms       integer     NOT NULL,
    evidence_ids     jsonb       NOT NULL DEFAULT '[]',
    error            text,
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX tool_executions_investigation ON ai.tool_executions (investigation_id);
