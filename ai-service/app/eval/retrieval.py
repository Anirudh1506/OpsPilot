"""Retrieval evaluation: labelled queries -> expected document; recall@k and MRR per search mode."""

from app import rag

# Queries phrased as responders would, not copied from the documents.
QUERIES = [
    ("many services failing with connection not available, database full", "runbook/db-connection-exhaustion"),
    ("checkout errors after we shipped a new version of order-service", "runbook/deployment-regression"),
    ("order confirmation emails slow, checkout waiting on notification-service", "runbook/downstream-dependency-degradation"),
    ("heap almost full, long garbage collection pauses, container killed", "runbook/memory-exhaustion"),
    ("sequential scans after a schema migration removed an index", "runbook/slow-queries"),
    ("what should I check in the first minutes of an outage", "runbook/triage"),
    ("past incident where a backfill job used too many database connections", "incident/INC-2041"),
    ("previous case of SMTP relay latency slowing checkout", "incident/INC-2103"),
    ("customer complained about slow payments but nothing was wrong", "incident/INC-2189"),
    ("which services does order-service call during checkout", "architecture/system-overview"),
    ("max_connections of the shared postgres cluster", "service/database-service"),
    ("session cache size setting for logins", "service/user-service"),
]


def evaluate(k: int = 3, modes=("vector", "keyword", "hybrid")) -> dict:
    out = {}
    for mode in modes:
        hits, rr = 0, 0.0
        misses = []
        for query, expected in QUERIES:
            ranked = [h["document_id"] for h in rag.search(query, top_k=10, mode=mode)]
            if expected in ranked[:k]:
                hits += 1
            else:
                misses.append(query)
            rr += 1 / (ranked.index(expected) + 1) if expected in ranked else 0
        out[mode] = {"recall_at_k": round(hits / len(QUERIES), 3), "mrr": round(rr / len(QUERIES), 3), "k": k,
                     "queries": len(QUERIES), "misses": misses}
    out["embedder"] = rag.embedder().name
    return out
