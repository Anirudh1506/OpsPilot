"""Banyan Memory: organizational memory shaped like a banyan tree.

- trunk: one root per organization.
- branches: one per service (structural); twigs: one per (service, failure category).
- leaves: episodic memories, one per investigation, filed under the root-cause service. They start as
  unverified "new growth" and become verified when a human-approved remediation is confirmed to work.
- procedural memories: remediations that worked, linked to their episode (resolved_by).
- semantic memories: consolidated patterns, formed when a twig has two or more verified episodes; versioned.
- cross-links (aerial roots): depends_on between service branches (from the dependency graph) and caused_by from
  a symptomatic service's branch to the root-cause branch. Retrieval follows them one hop, which is how a memory
  filed under notification-service reaches an incident reported on order-service.
- pruning archives unverified growth that was never confirmed.

Retrieval strategies, for comparison: none, flat (vector top-k over all memories), hierarchical (only the
affected services' subtrees), banyan (hierarchical + one hop of cross-links, verified memories boosted).
"""

import uuid
from datetime import UTC, datetime, timedelta

from psycopg.types.json import Jsonb

from app import db, rag
from app.simulator.environment import DEPENDENCIES, SERVICES

STRATEGIES = ("none", "flat", "hierarchical", "banyan")
VERIFIED_BOOST = 1.15


def _embed(text: str) -> tuple[str, str]:
    emb = rag.embedder()
    return emb.name, rag._vector(emb.embed([text], "document")[0])


def _node(conn, org, key, level, memory_type, title, content, parent_id=None, services=(), category=None,
          status="consolidated", verified=False, provenance=None) -> str:
    """Insert or return the live node with this key (structural nodes are created once)."""
    row = conn.execute("SELECT id FROM ai.memory_nodes WHERE organization_id = %s AND key = %s AND status <> 'archived' "
                       "ORDER BY version DESC LIMIT 1", (org, key)).fetchone()
    if row:
        return str(row["id"])
    model, vec = _embed(f"{title}\n{content}")
    node_id = str(uuid.uuid4())
    conn.execute("""INSERT INTO ai.memory_nodes (id, organization_id, parent_id, level, memory_type, key, title, content, services,
                    category, status, verified, provenance, embedding_model, embedding)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector)""",
                 (node_id, org, parent_id, level, memory_type, key, title, content, list(services), category, status,
                  verified, Jsonb(provenance or {}), model, vec))
    return node_id


def _link(conn, org, source, target, relation, weight=1.0):
    conn.execute("""INSERT INTO ai.memory_links (organization_id, source_id, target_id, relation, weight) VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT (source_id, target_id, relation) DO UPDATE SET weight = ai.memory_links.weight + 0.1""",
                 (org, source, target, relation, weight))


def ensure_tree(conn, org: str) -> dict[str, str]:
    """Trunk and service branches, with depends_on cross-links. Returns service -> branch id."""
    trunk = _node(conn, org, "trunk", "trunk", "structural", "Production estate", "All services of the organization")
    branches = {s: _node(conn, org, f"service:{s}", "branch", "structural", s, f"Memories about {s}", trunk, [s])
                for s in SERVICES}
    for s, deps in DEPENDENCIES.items():
        for d in deps:
            if d in branches:
                _link(conn, org, branches[s], branches[d], "depends_on", 0.8)
    return branches


def record_episode(org: str, investigation_id: str, incident: dict, report: dict, evidence_ids: list[str]) -> str | None:
    """New growth: an unverified episodic memory of this investigation's conclusion."""
    service, category = report.get("root_cause_service"), report.get("category")
    if not service or category in (None, "other"):
        return None
    with db.connect() as conn, conn.transaction():
        branches = ensure_tree(conn, org)
        twig = _node(conn, org, f"twig:{service}:{category}", "twig", "structural", f"{category} in {service}",
                     f"{category.replace('_', ' ')} incidents caused by {service}", branches[service], [service], category)
        leaf = _node(conn, org, f"episode:{investigation_id}", "leaf", "episodic", incident["title"],
                     f'Symptoms: {incident["description"]} Affected: {", ".join(incident["affected_services"])}. '
                     f'Root cause: {report["root_cause"]}', twig, [service] + incident["affected_services"], category,
                     status="new_growth", provenance={"investigation_id": investigation_id, "evidence_ids": evidence_ids,
                                                       "confidence": report.get("confidence")})
        for affected in incident["affected_services"]:
            if affected != service:
                _link(conn, org, branches[affected], branches[service], "caused_by", 1.0)
        for other in conn.execute("""SELECT id FROM ai.memory_nodes WHERE organization_id = %s AND level = 'leaf' AND category = %s
                                     AND id <> %s AND status <> 'archived'""", (org, category, leaf)).fetchall():
            _link(conn, org, leaf, str(other["id"]), "similar_to", 0.5)
    return leaf


def verify_episode(org: str, investigation_id: str, actor: str, action: dict) -> None:
    """A human-approved remediation worked: the episode is confirmed and the fix becomes procedural memory."""
    with db.connect() as conn, conn.transaction():
        leaf = conn.execute("""SELECT id, parent_id, services, category FROM ai.memory_nodes WHERE organization_id = %s AND key = %s
                               AND status <> 'archived'""", (org, f"episode:{investigation_id}")).fetchone()
        if not leaf:
            return
        conn.execute("""UPDATE ai.memory_nodes SET verified = true, status = 'consolidated', confidence = 0.9, updated_at = now(),
                        version = version + 1, provenance = provenance || %s WHERE id = %s""",
                     (Jsonb({"verified_by": actor, "verified_at": datetime.now(UTC).isoformat()}), leaf["id"]))
        detail = action.get("key") or action.get("version") or ""
        proc = _node(conn, org, f"procedure:{investigation_id}", "leaf", "procedural",
                     f'Fix: {action["type"]} {action["service"]} {detail}'.strip(),
                     f'{action["type"]} on {action["service"]} {detail} resolved {leaf["category"]}', leaf["parent_id"],
                     leaf["services"], leaf["category"], verified=True, provenance={"investigation_id": investigation_id, "approved_by": actor})
        _link(conn, org, str(leaf["id"]), proc, "resolved_by", 1.0)
        consolidate(conn, org, str(leaf["parent_id"]))


def consolidate(conn, org: str, twig_id: str) -> str | None:
    """Two or more verified episodes in a twig become (a new version of) a semantic pattern memory."""
    rows = conn.execute("""SELECT title, content, services, category FROM ai.memory_nodes WHERE parent_id = %s AND memory_type = 'episodic'
                           AND verified AND status <> 'archived' ORDER BY created_at""", (twig_id,)).fetchall()
    if len(rows) < 2:
        return None
    twig = conn.execute("SELECT key, services, category FROM ai.memory_nodes WHERE id = %s", (twig_id,)).fetchone()
    key = "pattern:" + twig["key"].removeprefix("twig:")
    prev = conn.execute("SELECT id, version FROM ai.memory_nodes WHERE organization_id = %s AND key = %s AND status <> 'archived'",
                        (org, key)).fetchone()
    if prev:
        conn.execute("UPDATE ai.memory_nodes SET status = 'archived', updated_at = now() WHERE id = %s", (prev["id"],))
    content = (f'Recurring pattern ({len(rows)} verified incidents): {twig["category"].replace("_", " ")} in {twig["services"][0]}. '
               + " | ".join(r["content"][-200:] for r in rows[-3:]))
    model, vec = _embed(content)
    node_id = str(uuid.uuid4())
    conn.execute("""INSERT INTO ai.memory_nodes (id, organization_id, parent_id, level, memory_type, key, title, content, services,
                    category, status, verified, confidence, version, provenance, embedding_model, embedding)
                    VALUES (%s,%s,%s,'leaf','semantic',%s,%s,%s,%s,%s,'consolidated',true,0.95,%s,%s,%s,%s::vector)""",
                 (node_id, org, twig_id, key, f'Pattern: {twig["category"]} in {twig["services"][0]}', content, twig["services"],
                  twig["category"], (prev["version"] + 1) if prev else 1, Jsonb({"episodes": len(rows)}), model, vec))
    return node_id


def prune(org: str, older_than: timedelta = timedelta(days=30)) -> int:
    """Archive unverified new growth that was never confirmed."""
    with db.connect() as conn:
        return conn.execute("""UPDATE ai.memory_nodes SET status = 'archived', updated_at = now() WHERE organization_id = %s
                               AND status = 'new_growth' AND NOT verified AND created_at < %s""",
                            (org, datetime.now(UTC) - older_than)).rowcount


def retrieve(org: str, incident: dict, strategy: str = "banyan", k: int = 3) -> list[dict]:
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown memory strategy: {strategy}")
    if strategy == "none":
        return []
    emb = rag.embedder()
    q = rag._vector(emb.embed([f'{incident["title"]} {incident["description"]}'], "query")[0])
    with db.connect() as conn:
        rows = conn.execute("""SELECT id, title, content, services, category, memory_type, verified, 1 - (embedding <=> %s::vector) AS sim
                               FROM ai.memory_nodes WHERE organization_id = %s AND level = 'leaf' AND status <> 'archived'
                               AND embedding_model = %s""", (q, org, emb.name)).fetchall()
        affected = set(incident["affected_services"])
        weights = {s: 1.0 for s in affected}
        if strategy == "banyan":
            for link in conn.execute("""SELECT bs.services[1] AS src, bt.services[1] AS dst, l.weight FROM ai.memory_links l
                                        JOIN ai.memory_nodes bs ON bs.id = l.source_id AND bs.level = 'branch'
                                        JOIN ai.memory_nodes bt ON bt.id = l.target_id AND bt.level = 'branch'
                                        WHERE l.organization_id = %s""", (org,)).fetchall():
                if link["src"] in affected:
                    weights[link["dst"]] = max(weights.get(link["dst"], 0), min(link["weight"], 1.0))
        scored = []
        for r in rows:
            if strategy == "flat":
                score = r["sim"]
            else:
                w = weights.get(r["services"][0], 0)  # services[0] is the branch the memory is filed under
                if not w:
                    continue
                score = r["sim"] * w * (VERIFIED_BOOST if strategy == "banyan" and r["verified"] else 1.0)
            scored.append((score, r))
        scored.sort(key=lambda x: -x[0])
        top = scored[:k]
        if top:
            conn.execute("UPDATE ai.memory_nodes SET access_count = access_count + 1, last_accessed_at = now() WHERE id = ANY(%s)",
                         ([r["id"] for _, r in top],))
    return [{"id": str(r["id"]), "title": r["title"], "content": r["content"][:400], "services": r["services"],
             "category": r["category"], "memory_type": r["memory_type"], "verified": r["verified"], "score": round(s, 4)}
            for s, r in top]


def stats(org: str) -> dict:
    with db.connect() as conn:
        nodes = conn.execute("""SELECT memory_type, status, verified, count(*) AS n FROM ai.memory_nodes WHERE organization_id = %s
                                GROUP BY 1, 2, 3""", (org,)).fetchall()
        links = conn.execute("SELECT relation, count(*) AS n FROM ai.memory_links WHERE organization_id = %s GROUP BY 1", (org,)).fetchall()
    return {"nodes": [dict(r) for r in nodes], "links": {r["relation"]: r["n"] for r in links}}
