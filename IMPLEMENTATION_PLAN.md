# Implementation Plan

Milestones run in order. Each one ends with passing tests, updated docs and an updated [TASKS.md](TASKS.md).

1. **Foundation:** repo layout, Docker Compose, PostgreSQL + pgvector, Spring Boot, FastAPI, React, service-to-service health. *(complete: verified with Docker Compose, including failure and recovery)*
2. **Core application:** auth, users and organizations (tenant isolation), incidents and lifecycle state machine, simulated environment and incident datasets with ground truth. *(complete: verified on Docker and locally)*
3. **Basic AI:** LLM provider interface, prompts, structured outputs, tool registry and executor (`get_metrics`, `get_logs`, ...), tool execution tracking.
4. **RAG:** runbook ingestion, chunking, embeddings, pgvector retrieval, citations, retrieval evaluation.
5. **Agent:** LangGraph investigation loop, hypotheses and evidence, routing, checkpointing, recovery.
6. **Banyan Memory:** hierarchical and graph memory plus a flat-vector baseline, and a comparative evaluation.
7. **Token optimization:** accounting, budget enforcement, adaptive planning, graceful stop.
8. **MCP:** MCP server for the operational tools, MCP client, permission boundaries.
9. **Evaluation and polish:** benchmark, workflow and memory comparisons, UI polish.
10. **Deployment readiness:** production Docker config, migrations, security review, AWS prep.
