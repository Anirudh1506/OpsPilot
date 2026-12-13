"""Simulation runs: which scenario was started for which organization, and when."""

import uuid
from datetime import datetime

import psycopg

from app.simulator.generator import Run

# ponytail: idempotent DDL at startup; switch to versioned migrations when a sim table first needs an ALTER.
SCHEMA_SQL = """
CREATE SCHEMA IF NOT EXISTS sim;
CREATE TABLE IF NOT EXISTS sim.scenario_runs (
    id              uuid PRIMARY KEY,
    organization_id uuid NOT NULL,
    scenario_id     text NOT NULL,
    onset_at        timestamptz NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS scenario_runs_org_onset ON sim.scenario_runs (organization_id, onset_at);
"""


def ensure_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_SQL)


def create_run(conn: psycopg.Connection, organization_id: uuid.UUID, scenario_id: str, onset_at: datetime) -> Run:
    run_id = uuid.uuid4()
    conn.execute("INSERT INTO sim.scenario_runs (id, organization_id, scenario_id, onset_at) VALUES (%s, %s, %s, %s)",
                 (run_id, organization_id, scenario_id, onset_at))
    return {"id": str(run_id), "scenario_id": scenario_id, "onset_at": onset_at}


def runs_for(conn: psycopg.Connection, organization_id: uuid.UUID) -> list[Run]:
    # ponytail: loads every run of the org; filter by time window once orgs accumulate many runs.
    rows = conn.execute("SELECT id, scenario_id, onset_at FROM sim.scenario_runs WHERE organization_id = %s ORDER BY onset_at",
                        (organization_id,)).fetchall()
    return [{"id": str(r["id"]), "scenario_id": r["scenario_id"], "onset_at": r["onset_at"]} for r in rows]
