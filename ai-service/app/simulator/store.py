"""Simulation runs and the simulated execution of approved remediations."""

import uuid
from datetime import datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from app.simulator.generator import Run
from app.simulator.scenarios import SCENARIOS

ACTION_TYPES = ("restart_service", "rollback_deployment", "revert_config", "set_config")


def create_run(conn: psycopg.Connection, organization_id: uuid.UUID, scenario_id: str, onset_at: datetime) -> Run:
    run_id = uuid.uuid4()
    conn.execute("INSERT INTO sim.scenario_runs (id, organization_id, scenario_id, onset_at) VALUES (%s, %s, %s, %s)",
                 (run_id, organization_id, scenario_id, onset_at))
    return {"id": str(run_id), "scenario_id": scenario_id, "onset_at": onset_at, "mitigated_at": None}


def runs_for(conn: psycopg.Connection, organization_id: uuid.UUID | str) -> list[Run]:
    # ponytail: loads every run of the org; filter by time window once orgs accumulate many runs.
    rows = conn.execute("SELECT id, scenario_id, onset_at, mitigated_at FROM sim.scenario_runs WHERE organization_id = %s ORDER BY onset_at",
                        (organization_id,)).fetchall()
    return [{"id": str(r["id"]), "scenario_id": r["scenario_id"], "onset_at": r["onset_at"], "mitigated_at": r["mitigated_at"]}
            for r in rows]


def _mitigates(action: dict, matcher: dict) -> bool:
    return all(action.get(k) == v for k, v in matcher.items())


def execute_remediation(conn: psycopg.Connection, organization_id: str, action: dict, now: datetime) -> dict:
    """Simulate an approved action. It mitigates every active run of the org whose ground-truth remediation it matches.

    Idempotent per (organization, action id): re-executing returns the first outcome.
    """
    if action["type"] not in ACTION_TYPES:
        raise ValueError(f"unsupported action type: {action['type']}")
    with conn.transaction():
        prior = conn.execute("SELECT outcome, mitigated_run, executed_at FROM sim.remediations WHERE organization_id = %s AND action_id = %s",
                             (organization_id, action["id"])).fetchone()
        if prior:
            return {"outcome": prior["outcome"], "mitigated_run": prior["mitigated_run"] and str(prior["mitigated_run"]),
                    "executed_at": prior["executed_at"], "idempotent_replay": True}
        mitigated = None
        for run in runs_for(conn, organization_id):
            scenario = SCENARIOS[run["scenario_id"]]
            active = run["onset_at"] <= now < run["onset_at"] + timedelta(minutes=scenario["duration_min"]) and not run["mitigated_at"]
            if active and any(_mitigates(action, m) for m in scenario["ground_truth"]["remediation"]):
                conn.execute("UPDATE sim.scenario_runs SET mitigated_at = %s WHERE id = %s", (now, run["id"]))
                mitigated = run["id"]
                break
        outcome = "mitigated" if mitigated else "no_effect"
        params = {k: v for k, v in action.items() if k not in ("id", "type", "service")}
        conn.execute("""INSERT INTO sim.remediations (id, organization_id, action_id, action_type, target_service, parameters,
                        mitigated_run, outcome, executed_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                     (uuid.uuid4(), organization_id, action["id"], action["type"], action["service"], Jsonb(params),
                      mitigated, outcome, now))
    return {"outcome": outcome, "mitigated_run": mitigated, "executed_at": now, "idempotent_replay": False}
