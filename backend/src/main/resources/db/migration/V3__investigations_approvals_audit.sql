-- Lifecycle: COMPLETED becomes RESOLVED; incidents record detection, resolution and root cause.
ALTER TABLE incidents DROP CONSTRAINT incidents_status_check;
UPDATE incidents SET status = 'RESOLVED' WHERE status = 'COMPLETED';
UPDATE incident_status_changes SET to_status = 'RESOLVED' WHERE to_status = 'COMPLETED';
UPDATE incident_status_changes SET from_status = 'RESOLVED' WHERE from_status = 'COMPLETED';
ALTER TABLE incidents ADD CONSTRAINT incidents_status_check
    CHECK (status IN ('OPEN', 'INVESTIGATING', 'AWAITING_APPROVAL', 'RESOLVED', 'FAILED', 'CANCELLED'));
ALTER TABLE incidents ADD COLUMN detected_at timestamptz;
UPDATE incidents SET detected_at = started_at;
ALTER TABLE incidents ALTER COLUMN detected_at SET NOT NULL;
ALTER TABLE incidents ADD COLUMN resolved_at timestamptz;
ALTER TABLE incidents ADD COLUMN root_cause text;
ALTER TABLE incidents ADD COLUMN resolution_summary text;

-- System-driven transitions (investigation results) have no human actor.
ALTER TABLE incident_status_changes ALTER COLUMN changed_by DROP NOT NULL;

-- One row per AI investigation; id is the AI service's investigation id. Full state lives in the AI service.
CREATE TABLE investigations (
    id                uuid PRIMARY KEY,
    organization_id   uuid        NOT NULL REFERENCES organizations (id),
    incident_id       uuid        NOT NULL REFERENCES incidents (id),
    status            varchar(30) NOT NULL CHECK (status IN ('QUEUED', 'RUNNING', 'AWAITING_APPROVAL', 'COMPLETED', 'FAILED', 'CANCELLED')),
    token_budget      integer     NOT NULL CHECK (token_budget > 0),
    memory_strategy   varchar(20) NOT NULL,
    provider          varchar(20) NOT NULL,
    completion_reason varchar(60),
    outcome           varchar(40),
    tokens_used       integer     NOT NULL DEFAULT 0,
    llm_calls         integer     NOT NULL DEFAULT 0,
    tool_calls        integer     NOT NULL DEFAULT 0,
    error             text,
    started_by        uuid        NOT NULL REFERENCES users (id),
    created_at        timestamptz NOT NULL,
    updated_at        timestamptz NOT NULL,
    version           bigint      NOT NULL
);
CREATE INDEX investigations_incident ON investigations (incident_id, created_at DESC);
-- At most one active investigation per incident: concurrent starts can't both succeed.
CREATE UNIQUE INDEX investigations_one_active ON investigations (incident_id) WHERE status IN ('QUEUED', 'RUNNING', 'AWAITING_APPROVAL');

-- Remediation proposed by an investigation; executed (simulated) only after an ADMIN approves it.
CREATE TABLE remediation_actions (
    id               uuid PRIMARY KEY,  -- the AI service's action id
    organization_id  uuid        NOT NULL REFERENCES organizations (id),
    incident_id      uuid        NOT NULL REFERENCES incidents (id),
    investigation_id uuid        NOT NULL REFERENCES investigations (id),
    action_type      varchar(40) NOT NULL CHECK (action_type IN ('restart_service', 'rollback_deployment', 'revert_config', 'set_config')),
    target_service   varchar(63) NOT NULL,
    config_key       varchar(200),
    config_value     varchar(500),
    target_version   varchar(100),
    rationale        text        NOT NULL,
    risk             text        NOT NULL,
    evidence_ids     text[]      NOT NULL,
    status           varchar(20) NOT NULL CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXECUTED', 'FAILED')),
    decided_by       uuid REFERENCES users (id),
    decided_at       timestamptz,
    decision_reason  text,
    result           text,
    executed_at      timestamptz,
    created_at       timestamptz NOT NULL,
    version          bigint      NOT NULL,
    CHECK (status = 'PENDING' OR decided_by IS NOT NULL)
);
CREATE INDEX remediation_actions_incident ON remediation_actions (incident_id);
CREATE INDEX remediation_actions_org_status ON remediation_actions (organization_id, status);

-- Append-only audit trail: who did what, when, and why.
CREATE TABLE audit_events (
    id              uuid PRIMARY KEY,
    organization_id uuid        NOT NULL REFERENCES organizations (id),
    incident_id     uuid REFERENCES incidents (id),
    actor_id        uuid REFERENCES users (id),  -- null: the system (investigation results)
    action          varchar(60) NOT NULL,
    details         text        NOT NULL,        -- JSON
    created_at      timestamptz NOT NULL
);
CREATE INDEX audit_events_incident ON audit_events (incident_id, created_at);
CREATE INDEX audit_events_org ON audit_events (organization_id, created_at DESC);
