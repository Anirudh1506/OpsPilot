from app import rag
from app.eval import retrieval


def test_chunking_keeps_sections_and_metadata():
    meta, sections = rag.parse_document(rag.KNOWLEDGE_DIR / "runbooks" / "db-connection-exhaustion.md")
    assert meta["category"] == "connection_pool_exhaustion" and meta["remediation"][0]["type"] == "revert_config"
    assert [s for s, _ in sections] == ["Symptoms", "Diagnosis", "Mitigation", "Escalation"]


def test_hashing_embedder_is_deterministic_and_normalized():
    a, b = rag.HashingEmbedder().embed(["connection pool exhausted", "connection pool exhausted"], "query")
    assert a == b and abs(sum(v * v for v in a) - 1) < 1e-6 and len(a) == rag.DIMENSIONS


def test_ingest_is_idempotent(prepared_db):
    assert rag.ingest()["documents"] == 0


def test_metadata_filters(prepared_db):
    hits = rag.search("connection timeouts", doc_types=["service_doc"], services=["notification-service"], top_k=5)
    assert hits and all(h["doc_type"] == "service_doc" and "notification-service" in h["services"] for h in hits)


def test_retrieval_quality_floor(prepared_db):
    """Hybrid retrieval on the labelled query set: the expected document in the top 3 for most queries."""
    results = retrieval.evaluate(k=3)
    assert results["hybrid"]["recall_at_k"] >= 0.8
    assert results["hybrid"]["mrr"] >= 0.7
