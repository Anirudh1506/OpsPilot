-- pgvector is needed for RAG and memory (Milestone 4+). Enabling it here makes a
-- missing extension fail at startup instead of mid-investigation.
CREATE EXTENSION IF NOT EXISTS vector;
