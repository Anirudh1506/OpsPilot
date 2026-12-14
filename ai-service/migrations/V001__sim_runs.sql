-- Simulator: which scenario was started for which organization, and when.
CREATE SCHEMA IF NOT EXISTS sim;
CREATE TABLE IF NOT EXISTS sim.scenario_runs (
    id              uuid PRIMARY KEY,
    organization_id uuid NOT NULL,
    scenario_id     text NOT NULL,
    onset_at        timestamptz NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS scenario_runs_org_onset ON sim.scenario_runs (organization_id, onset_at);
