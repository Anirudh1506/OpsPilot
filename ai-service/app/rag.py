"""Retrieval-augmented knowledge: runbooks, service docs, architecture and past incident reports.

Pipeline: markdown + YAML front matter -> normalize -> chunk by "## " section -> embed -> ai.chunks (pgvector + tsvector).
Search: vector similarity and Postgres full-text, fused with reciprocal rank fusion, with metadata filters
(document type, services). Every hit carries its document id, section and chunk id for attribution.
"""

import hashlib
import math
import os
import re
from pathlib import Path

import yaml
from psycopg.types.json import Jsonb

from app import db
from app.observability import log_event

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"
DIMENSIONS = 1024
RRF_K = 60


class HashingEmbedder:
    """Deterministic, offline embedder: signed feature hashing of word unigrams and bigrams, L2-normalized.

    Lexical, not semantic: it matches shared vocabulary, not paraphrases. It exists so the system and its tests
    run without an embedding API; set VOYAGE_API_KEY for semantic embeddings.
    """
    name = "hashing-v2"

    def embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        return [self._one(t) for t in texts]

    STOPWORDS = frozenset("a an and are as at be by for from has in is it its of on or that the this to was were with "
                          "service services".split())

    @staticmethod
    def _stem(word: str) -> str:
        for suffix in ("ing", "ion", "ed", "es", "s"):
            if word.endswith(suffix) and len(word) - len(suffix) >= 4:
                return word[: -len(suffix)]
        return word

    @classmethod
    def _one(cls, text: str) -> list[float]:
        words = [cls._stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in cls.STOPWORDS]
        vec = [0.0] * DIMENSIONS
        for feature in words + [f"{a} {b}" for a, b in zip(words, words[1:])]:
            h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest())
            vec[h % DIMENSIONS] += 1.0 if (h >> 32) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


class VoyageEmbedder:
    def __init__(self, model: str):
        import voyageai
        self.client = voyageai.Client()  # reads VOYAGE_API_KEY
        self.model = model
        self.name = f"voyage:{model}"

    def embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        return self.client.embed(texts, model=self.model, input_type=input_type, output_dimension=DIMENSIONS).embeddings


_embedder = None


def embedder():
    global _embedder
    if _embedder is None:
        _embedder = VoyageEmbedder(os.environ.get("VOYAGE_MODEL", "voyage-3.5")) if os.environ.get("VOYAGE_API_KEY") \
            else HashingEmbedder()
    return _embedder


def _vector(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def parse_document(path: Path) -> tuple[dict, list[tuple[str, str]]]:
    """Front matter and (section, text) chunks. The text before the first "## " is the document's preamble."""
    raw = path.read_text().replace("\r\n", "\n")
    _, front, body = raw.split("---\n", 2)
    meta = yaml.safe_load(front)
    sections, current, lines = [], "Overview", []
    for line in body.strip().splitlines():
        if line.startswith("## "):
            if any(l.strip() for l in lines):
                sections.append((current, "\n".join(lines).strip()))
            current, lines = line[3:].strip(), []
        elif not line.startswith("# "):
            lines.append(line)
    if any(l.strip() for l in lines):
        sections.append((current, "\n".join(lines).strip()))
    return meta, sections


def ingest(directory: Path = KNOWLEDGE_DIR) -> dict:
    """Idempotent: unchanged documents (same content hash and embedder) are skipped."""
    emb = embedder()
    stats = {"documents": 0, "chunks": 0, "skipped": 0}
    with db.connect() as conn:
        for path in sorted(directory.rglob("*.md")):
            content_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            meta, sections = parse_document(path)
            doc_id = meta["id"]
            row = conn.execute("""SELECT d.content_hash, count(c.id) AS n FROM ai.documents d
                                  LEFT JOIN ai.chunks c ON c.document_id = d.id AND c.embedding_model = %s
                                  WHERE d.id = %s GROUP BY d.content_hash""", (emb.name, doc_id)).fetchone()
            if row and row["content_hash"] == content_hash and row["n"] == len(sections):
                stats["skipped"] += 1
                continue
            title = meta["title"]
            vectors = emb.embed([f"{title}\n{s}\n{t}" for s, t in sections], "document")
            extra = {k: v for k, v in meta.items() if k not in ("id", "type", "title", "services", "version")}
            with conn.transaction():
                conn.execute("""INSERT INTO ai.documents (id, doc_type, title, services, path, version, content_hash, metadata, updated_at)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())
                                ON CONFLICT (id) DO UPDATE SET doc_type = excluded.doc_type, title = excluded.title,
                                  services = excluded.services, path = excluded.path, version = excluded.version,
                                  content_hash = excluded.content_hash, metadata = excluded.metadata, updated_at = now()""",
                             (doc_id, meta["type"], title, meta.get("services", []), str(path.relative_to(directory)),
                              str(meta.get("version", "1")), content_hash, Jsonb(extra)))
                conn.execute("DELETE FROM ai.chunks WHERE document_id = %s AND embedding_model = %s", (doc_id, emb.name))
                for i, ((section, text), vec) in enumerate(zip(sections, vectors)):
                    conn.execute("""INSERT INTO ai.chunks (id, document_id, ordinal, section, content, embedding_model, embedding)
                                    VALUES (%s, %s, %s, %s, %s, %s, %s::vector)""",
                                 (f"{doc_id}#{i}@{emb.name}", doc_id, i, section, text, emb.name, _vector(vec)))
            stats["documents"] += 1
            stats["chunks"] += len(sections)
    log_event("knowledge_ingested", embedder=emb.name, **stats)
    return stats


def search(query: str, doc_types: list[str] | None = None, services: list[str] | None = None, top_k: int = 5,
           mode: str = "hybrid", per_document: bool = True) -> list[dict]:
    """mode: vector | keyword | hybrid (reciprocal rank fusion of both). per_document keeps each document's best chunk."""
    emb = embedder()
    where = ["c.embedding_model = %(model)s"]
    params: dict = {"model": emb.name, "q": query, "n": max(top_k * 4, 20)}
    if doc_types:
        where.append("d.doc_type = ANY(%(types)s)")
        params["types"] = doc_types
    if services:
        where.append("d.services && %(services)s")
        params["services"] = services
    filters = " AND ".join(where)
    base = f"""SELECT c.id AS chunk_id, c.document_id, c.section, c.content, d.title, d.doc_type, d.services, d.metadata, d.version
               FROM ai.chunks c JOIN ai.documents d ON d.id = c.document_id WHERE {filters}"""
    ranked: dict[str, list[dict]] = {}
    with db.connect() as conn:
        if mode in ("vector", "hybrid"):
            params["v"] = _vector(emb.embed([query], "query")[0])
            ranked["vector"] = conn.execute(base + " ORDER BY c.embedding <=> %(v)s::vector LIMIT %(n)s", params).fetchall()
        if mode in ("keyword", "hybrid"):
            # OR of the query's terms: plainto_tsquery would AND them and miss most natural-language questions.
            terms = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in HashingEmbedder.STOPWORDS]
            params["tsq"] = " | ".join(terms) or "x"
            ranked["keyword"] = conn.execute(
                base + " AND c.tsv @@ to_tsquery('english', %(tsq)s) "
                       "ORDER BY ts_rank(c.tsv, to_tsquery('english', %(tsq)s), 1) DESC LIMIT %(n)s", params).fetchall()
    scores: dict[str, float] = {}
    rows: dict[str, dict] = {}
    for results in ranked.values():
        for rank, row in enumerate(results):
            scores[row["chunk_id"]] = scores.get(row["chunk_id"], 0.0) + 1.0 / (RRF_K + rank + 1)
            rows[row["chunk_id"]] = row
    best, seen = [], set()
    for c in sorted(scores, key=scores.get, reverse=True):
        if per_document and rows[c]["document_id"] in seen:
            continue
        seen.add(rows[c]["document_id"])
        best.append(c)
    return [{**rows[c], "score": round(scores[c], 5)} for c in best[:top_k]]
