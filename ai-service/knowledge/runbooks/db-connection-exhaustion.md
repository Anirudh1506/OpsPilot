---
id: runbook/db-connection-exhaustion
type: runbook
title: Database connection exhaustion
services: [database-service, payment-api, order-service, user-service]
category: connection_pool_exhaustion
version: "3"
remediation:
  - {type: revert_config, target: triggering_change, description: Revert the configuration change that increased connection demand}
  - {type: restart_service, target: triggering_service, description: Restart the service holding connections (temporary relief only)}
---
# Database connection exhaustion

## Symptoms
- Many services fail at once with errors like "Connection is not available, request timed out" or "Failed to obtain JDBC Connection".
- database-service db_connections pinned at max_connections (200).
- database-service logs "remaining connection slots are reserved for non-replication superuser connections".
- Query latency on database-service is usually near normal: the database is not slow, it is full.

## Diagnosis
1. Check database-service db_connections. At or above 190 of 200 means the pool is exhausted.
2. Check database-service latency. Normal latency with saturated connections points to connection hoarding, not slow queries.
3. Look for recent configuration changes that raise concurrency, worker counts or pool sizes (for example report.export.concurrency, pool.max_size) on any service that uses the database.
4. Search the logs of the suspect service for batch or export jobs starting many workers.

## Mitigation
- Revert the configuration change that increased connection demand. Connections drain within minutes.
- If no change is found, restart the service holding the most connections. This only buys time.
- Do not raise max_connections on the database without a capacity review.

## Escalation
Page the database on-call if connections stay saturated 10 minutes after mitigation.
