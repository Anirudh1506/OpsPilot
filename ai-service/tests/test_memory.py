import uuid

from app import db, memory

REPORT = {"root_cause_service": "notification-service", "category": "downstream_degradation", "confidence": 0.9,
          "root_cause": "SMTP relay slow; notification-service slowed order-service checkout"}
INCIDENT = {"title": "Slow checkouts on order-service", "description": "order-service p95 latency high, checkout slow",
            "affected_services": ["order-service"]}


def remember(org, verified=True):
    iid = str(uuid.uuid4())
    memory.record_episode(org, iid, INCIDENT, REPORT, ["E1"])
    if verified:
        memory.verify_episode(org, iid, "alice", {"type": "set_config", "service": "order-service", "key": "notification.dispatch.mode"})
    return iid


def test_episode_starts_unverified_and_is_verified_by_approval(prepared_db):
    org = str(uuid.uuid4())
    iid = remember(org, verified=False)
    with db.connect() as conn:
        node = conn.execute("SELECT status, verified, level, memory_type FROM ai.memory_nodes WHERE organization_id = %s AND key = %s",
                            (org, f"episode:{iid}")).fetchone()
    assert (node["status"], node["verified"], node["level"], node["memory_type"]) == ("new_growth", False, "leaf", "episodic")
    memory.verify_episode(org, iid, "alice", {"type": "restart_service", "service": "order-service"})
    s = memory.stats(org)
    assert s["links"]["resolved_by"] == 1 and s["links"]["caused_by"] == 1 and s["links"]["depends_on"] >= 5
    assert any(n["memory_type"] == "procedural" and n["verified"] for n in s["nodes"])


def test_cross_links_reach_root_cause_branch(prepared_db):
    org = str(uuid.uuid4())
    remember(org)
    incident = {**INCIDENT, "title": "order-service checkout latency"}
    assert memory.retrieve(org, incident, "none") == []
    hierarchical = memory.retrieve(org, incident, "hierarchical")
    banyan = memory.retrieve(org, incident, "banyan")
    # Filed under notification-service: only the cross-link (order-service caused_by notification-service) reaches it.
    assert hierarchical == []
    assert banyan and banyan[0]["services"][0] == "notification-service"
    assert memory.retrieve(org, incident, "flat")


def test_consolidation_versions_semantic_memory(prepared_db):
    org = str(uuid.uuid4())
    remember(org)
    remember(org)
    remember(org)
    with db.connect() as conn:
        rows = conn.execute("""SELECT version, status FROM ai.memory_nodes WHERE organization_id = %s AND memory_type = 'semantic'
                               ORDER BY version""", (org,)).fetchall()
    assert [(r["version"], r["status"]) for r in rows] == [(1, "archived"), (2, "consolidated")]


def test_pruning_archives_unconfirmed_growth_only(prepared_db):
    from datetime import timedelta
    org = str(uuid.uuid4())
    remember(org, verified=False)
    remember(org, verified=True)
    assert memory.prune(org, older_than=timedelta(seconds=-1)) == 1
    assert memory.retrieve(org, INCIDENT, "flat", k=10)  # verified memories survive


def test_memory_is_tenant_scoped(prepared_db):
    org = str(uuid.uuid4())
    remember(org)
    assert memory.retrieve(str(uuid.uuid4()), INCIDENT, "flat") == []
