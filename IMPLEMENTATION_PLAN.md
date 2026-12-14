# Implementation Plan

Milestones 1–9 are complete for the local MVP; status and verification are in [TASKS.md](TASKS.md).

1. **Foundation:** repo layout, Docker Compose, PostgreSQL + pgvector, Spring Boot, FastAPI, React, health. *(complete)*
2. **Core application:** auth, tenancy, incidents and lifecycle, simulated environment with ground truth. *(complete)*
3. **Basic AI:** LLM providers (Anthropic + heuristic), versioned prompts, structured outputs, 7 tools, execution tracking. *(complete)*
4. **RAG:** knowledge corpus, chunking, embeddings, hybrid pgvector + full-text retrieval, citations, retrieval evaluation. *(complete)*
5. **Agent:** LangGraph loop with hypotheses and evidence, checkpointing, recovery, approval interrupt. *(complete)*
6. **Banyan Memory:** hierarchical + cross-linked memory and three baselines, comparative evaluation. *(complete)*
7. **Token optimization:** budget tiers, report reserve, per-call accounting, graceful stop. *(complete)*
8. **MCP:** MCP server for the tools, MCP client used by the agent, header-scoped tenancy. *(complete)*
9. **Evaluation and polish:** benchmark, approvals and audit UI, stats, E2E script. *(complete)*
10. **Deployment readiness (AWS):** *not started.* See "Next steps" in [TASKS.md](TASKS.md).
