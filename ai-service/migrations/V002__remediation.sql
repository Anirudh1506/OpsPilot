-- A run is mitigated when an approved remediation that addresses its cause is executed.
ALTER TABLE sim.scenario_runs ADD COLUMN mitigated_at timestamptz;

CREATE TABLE sim.remediations (
    id              uuid PRIMARY KEY,
    organization_id uuid        NOT NULL,
    action_id       text        NOT NULL,
    action_type     text        NOT NULL,
    target_service  text        NOT NULL,
    parameters      jsonb       NOT NULL DEFAULT '{}',
    mitigated_run   uuid        REFERENCES sim.scenario_runs (id),
    outcome         text        NOT NULL,
    executed_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, action_id)  -- idempotent execution
);
