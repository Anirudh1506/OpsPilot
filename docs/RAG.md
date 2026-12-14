# Retrieval-augmented generation

Code: [ai-service/app/rag.py](../ai-service/app/rag.py). Corpus: [ai-service/knowledge/](../ai-service/knowledge/) (18 markdown documents).

| Folder | Contents | `doc_type` |
|---|---|---|
| `runbooks/` | 6 runbooks (DB connection exhaustion, deployment regression, downstream degradation, memory exhaustion, slow queries, triage). Each carries machine-readable `remediation` templates | `runbook` |
| `services/` | 5 service docs (owners, dependencies, known failure modes) | `service` |
| `architecture/` | System overview | `architecture` |
| `incidents/` | 6 historical incident reports (INC-2041 … INC-2189) | `incident` |

## Pipeline

1. **Parse**: YAML front matter (title, services, doc type, remediation templates), then one chunk per `## ` section (the title is prepended).
2. **Embed**: `VoyageEmbedder` (`voyage-3.5`, 1024 dims) when `VOYAGE_API_KEY` is set, otherwise `HashingEmbedder` (`hashing-v2`: stopwords,
   crude stemming, unigram + bigram feature hashing into 1024 dims). The hashing embedder is lexical, not semantic. It exists so everything
   runs offline and deterministically.
3. **Store**: `ai.documents` + `ai.chunks` (`vector(1024)` with an HNSW cosine index, plus a generated `tsvector` column). Ingest runs at startup
   and is idempotent by content hash and embedder name. Changing the embedder re-embeds.
4. **Search** `search(query, doc_types, services, top_k, mode)`:
   - `vector`: cosine similarity.
   - `keyword`: PostgreSQL full text (OR of the query's non-stopword terms, `ts_rank` normalised by length).
   - `hybrid` (default): reciprocal rank fusion of the two lists (k = 60).
   - Results are deduplicated per document (best chunk wins) and filtered by doc type and service metadata.
5. **Cite**: each result becomes `K` evidence with document, section and source path. The report's `retrieved` claims cite these ids,
   and the report lists its sources.

Retrieval is used twice: once up front (`retrieve_knowledge`), and as the `search_runbooks` / `search_historical_incidents` tools the planner can call.

## Evaluation

[app/eval/retrieval.py](../ai-service/app/eval/retrieval.py): 12 hand-labelled queries (symptom phrasing, not document titles), each with the
document that should be retrieved. Run with the benchmark. Last measured (hashing embedder, k = 3):

| Mode | Recall@3 | MRR |
|---|---|---|
| vector | 0.917 | 0.706 |
| keyword | 0.917 | 0.747 |
| hybrid | 0.917 | 0.720 |

On this small, keyword-friendly corpus with a lexical embedder, hybrid does **not** beat keyword search. It is the default because it should
help once a semantic embedder (Voyage) is configured, which has not been measured here. `tests/test_rag.py` enforces a floor
(hybrid recall@3 ≥ 0.8, MRR ≥ 0.7).

## Limits

- 18 documents is a toy corpus. The numbers above say little about a real knowledge base.
- One missed query is a vocabulary gap the lexical embedder cannot bridge.
- Voyage embeddings are implemented but untested against the live API.
