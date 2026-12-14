"""Runs investigations in the background, persists progress, and resumes them after approval or a crash.

ai.investigations holds status and a UI snapshot of the graph state after every node; LangGraph's
PostgresSaver (tables in the ai schema) holds the authoritative checkpoints, keyed by investigation id.
"""

import atexit
import uuid
from concurrent.futures import ThreadPoolExecutor

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app import db
from app.investigation import graph as graph_module
from app.observability import correlation_id, log_event

ACTIVE = ("QUEUED", "RUNNING", "AWAITING_APPROVAL")
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="investigation")
_graph = None
_pool: ConnectionPool | None = None


def init() -> None:
    global _graph, _pool
    if _graph is not None:
        return
    _pool = ConnectionPool(db.DATABASE_URL, min_size=1, max_size=5, open=True,
                           kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row,
                                   "options": "-c search_path=ai"})
    atexit.register(close)
    saver = PostgresSaver(_pool)
    saver.setup()
    _graph = graph_module.build(saver)


def close() -> None:
    global _graph, _pool
    if _pool is not None:
        _pool.close()
    _graph, _pool = None, None


def _config(investigation_id: str) -> dict:
    return {"configurable": {"thread_id": investigation_id}, "recursion_limit": 60}


def _update(investigation_id: str, **fields) -> None:
    sets = ", ".join(f"{k} = %({k})s" for k in fields)
    with db.connect() as conn:
        conn.execute(f"UPDATE ai.investigations SET {sets}, updated_at = now() WHERE id = %(id)s",
                     {**{k: Jsonb(v) if isinstance(v, (dict, list)) else v for k, v in fields.items()}, "id": investigation_id})


def _status(investigation_id: str) -> str:
    with db.connect() as conn:
        return conn.execute("SELECT status FROM ai.investigations WHERE id = %s", (investigation_id,)).fetchone()["status"]


PROGRESS_KEYS = ("limits", "memories", "hypotheses", "evidence", "executed", "iteration", "events", "usage", "completion_reason",
                 "report", "actions", "decisions", "remediation_results", "memory_episode_id", "outcome")


def _run(investigation_id: str, graph_input, cid: str = "-") -> None:
    correlation_id.set(cid)
    config = _config(investigation_id)
    try:
        _update(investigation_id, status="RUNNING")
        for snapshot in _graph.stream(graph_input, config, stream_mode="values"):
            if _status(investigation_id) == "CANCELLED":
                log_event("investigation_cancelled", investigation_id=investigation_id)
                return
            _update(investigation_id, progress={k: snapshot.get(k) for k in PROGRESS_KEYS})
        state = _graph.get_state(config)
        values = state.values
        status = "AWAITING_APPROVAL" if state.next else "COMPLETED"
        _update(investigation_id, status=status, completion_reason=values.get("completion_reason"),
                progress={k: values.get(k) for k in PROGRESS_KEYS})
        log_event("investigation_paused" if state.next else "investigation_finished", investigation_id=investigation_id,
                  status=status, completion_reason=values.get("completion_reason"), outcome=values.get("outcome"),
                  tokens=values.get("usage", {}).get("total_tokens"))
    except Exception as e:
        log_event("investigation_failed", investigation_id=investigation_id, error=repr(e))
        _update(investigation_id, status="FAILED", error=f"{type(e).__name__}: {e}"[:1000])


def start(organization_id: str, incident: dict, request: dict, background: bool = True) -> str:
    init()
    investigation_id = str(uuid.uuid4())
    with db.connect() as conn:
        conn.execute("""INSERT INTO ai.investigations (id, organization_id, incident_id, status, provider, token_budget, request)
                        VALUES (%s, %s, %s, 'QUEUED', %s, %s, %s)""",
                     (investigation_id, organization_id, incident["id"], request["provider"], request["token_budget"],
                      Jsonb({"incident": incident, **request})))
    graph_input = {"investigation_id": investigation_id, "organization_id": organization_id, "incident": incident, "request": request}
    log_event("investigation_started", investigation_id=investigation_id, incident_id=incident["id"], **request)
    if background:
        _executor.submit(_run, investigation_id, graph_input, correlation_id.get())
    else:
        _run(investigation_id, graph_input, correlation_id.get())
    return investigation_id


def get(investigation_id: str, organization_id: str) -> dict | None:
    with db.connect() as conn:
        return conn.execute("""SELECT id, organization_id, incident_id, status, provider, token_budget, request, progress,
                               completion_reason, error, created_at, updated_at FROM ai.investigations
                               WHERE id = %s AND organization_id = %s""", (investigation_id, organization_id)).fetchone()


class InvalidState(Exception):
    pass


def resume(investigation_id: str, organization_id: str, decisions: list[dict], background: bool = True) -> None:
    """Resume the approval interrupt with the human decisions (one per proposed action)."""
    init()
    inv = get(investigation_id, organization_id)
    if inv is None:
        raise KeyError(investigation_id)
    if inv["status"] != "AWAITING_APPROVAL":
        raise InvalidState(f"investigation is {inv['status']}, not AWAITING_APPROVAL")
    proposed = {a["id"] for a in inv["progress"].get("actions") or []}
    decided = {d["action_id"] for d in decisions}
    if decided != proposed:
        raise InvalidState("decisions must cover exactly the proposed actions")
    with db.connect() as conn:  # compare-and-set: a concurrent resume of the same interrupt loses
        if conn.execute("UPDATE ai.investigations SET status = 'QUEUED', updated_at = now() WHERE id = %s AND status = 'AWAITING_APPROVAL'",
                        (investigation_id,)).rowcount != 1:
            raise InvalidState("investigation is no longer awaiting approval")
    args = (investigation_id, Command(resume=decisions), correlation_id.get())
    _executor.submit(_run, *args) if background else _run(*args)


def cancel(investigation_id: str, organization_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute("""UPDATE ai.investigations SET status = 'CANCELLED', completion_reason = 'cancelled', updated_at = now()
                               WHERE id = %s AND organization_id = %s AND status = ANY(%s)""",
                            (investigation_id, organization_id, list(ACTIVE))).rowcount == 1


def recover() -> int:
    """After a restart, continue investigations that were running: from their last checkpoint if they have one."""
    init()
    with db.connect() as conn:
        rows = conn.execute("SELECT id, organization_id, request FROM ai.investigations WHERE status IN ('QUEUED', 'RUNNING')").fetchall()
    for r in rows:
        iid = str(r["id"])
        has_checkpoint = _graph.get_state(_config(iid)).values
        req = dict(r["request"])
        incident = req.pop("incident")
        graph_input = None if has_checkpoint else {"investigation_id": iid, "organization_id": str(r["organization_id"]),
                                                   "incident": incident, "request": req}
        log_event("investigation_recovered", investigation_id=iid, from_checkpoint=bool(has_checkpoint))
        _executor.submit(_run, iid, graph_input)
    return len(rows)
