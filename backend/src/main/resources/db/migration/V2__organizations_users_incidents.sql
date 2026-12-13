CREATE TABLE organizations (
    id         uuid PRIMARY KEY,
    name       varchar(200) NOT NULL,
    created_at timestamptz  NOT NULL
);

CREATE TABLE users (
    id              uuid PRIMARY KEY,
    organization_id uuid         NOT NULL REFERENCES organizations (id),
    email           varchar(320) NOT NULL UNIQUE,  -- stored lowercased; login identifier
    display_name    varchar(200) NOT NULL,
    password_hash   varchar(100) NOT NULL,
    role            varchar(20)  NOT NULL CHECK (role IN ('ADMIN', 'MEMBER')),
    created_at      timestamptz  NOT NULL
);
CREATE INDEX users_organization ON users (organization_id);

CREATE TABLE incidents (
    id                uuid PRIMARY KEY,
    organization_id   uuid         NOT NULL REFERENCES organizations (id),
    title             varchar(200) NOT NULL,
    description       text         NOT NULL,
    severity          varchar(10)  NOT NULL CHECK (severity IN ('SEV1', 'SEV2', 'SEV3', 'SEV4')),
    status            varchar(30)  NOT NULL CHECK (status IN ('OPEN', 'INVESTIGATING', 'AWAITING_APPROVAL', 'COMPLETED', 'FAILED', 'CANCELLED')),
    affected_services text[]       NOT NULL,
    started_at        timestamptz  NOT NULL,
    ended_at          timestamptz,
    simulation_run_id uuid,        -- set when created from a simulator scenario
    created_by        uuid         NOT NULL REFERENCES users (id),
    created_at        timestamptz  NOT NULL,
    updated_at        timestamptz  NOT NULL,
    version           bigint       NOT NULL,  -- optimistic locking
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE INDEX incidents_org_created ON incidents (organization_id, created_at DESC);

-- Append-only lifecycle audit trail.
CREATE TABLE incident_status_changes (
    id          uuid PRIMARY KEY,
    incident_id uuid        NOT NULL REFERENCES incidents (id),
    from_status varchar(30),
    to_status   varchar(30) NOT NULL,
    reason      text,
    changed_by  uuid        NOT NULL REFERENCES users (id),
    changed_at  timestamptz NOT NULL
);
CREATE INDEX incident_status_changes_incident ON incident_status_changes (incident_id, changed_at);
