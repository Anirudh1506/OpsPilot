---
id: runbook/slow-queries
type: runbook
title: Database query latency regression
services: [database-service, order-service, payment-api]
category: slow_queries
version: "2"
remediation:
  - {type: rollback_deployment, target: triggering_change, description: Roll back the schema migration that changed indexes}
---
# Database query latency regression

## Symptoms
- database-service query latency jumps from single-digit milliseconds to hundreds; database CPU near 90%.
- Slow query log entries ("duration: 2450 ms statement: SELECT ...").
- Callers (order-service) time out with QueryTimeoutException.
- Connections rise but stay below max_connections: queries are slow, the pool is not exhausted.

## Diagnosis
1. Check database-service latency and cpu_utilization.
2. Search database-service logs for "duration:" to find the slow statements.
3. List database-service deployments: schema migrations (migrations-NNN) that drop or rebuild indexes are the usual cause.

## Mitigation
- Roll back the migration (recreate the dropped index).
- If rollback is impossible, create the index concurrently by hand, with DBA approval.
