---
id: runbook/memory-exhaustion
type: runbook
title: JVM memory exhaustion and OOM restarts
services: [user-service, order-service, payment-api]
category: resource_exhaustion
version: "4"
remediation:
  - {type: revert_config, target: triggering_change, description: Revert the cache or buffer configuration that removed a memory bound}
  - {type: restart_service, target: triggering_service, description: Restart to reclaim memory (memory will grow again unless the cause is fixed)}
---
# JVM memory exhaustion

## Symptoms
- memory_utilization climbs steadily for an hour or more, then sits above 90%.
- Long GC pauses ("GC pause (G1 Evacuation Pause)") followed by java.lang.OutOfMemoryError: Java heap space.
- Container restarts with exit code 137 (OOMKilled); latency spikes and intermittent errors around each restart.

## Diagnosis
1. Check memory_utilization over the last few hours: a steady climb means growth, not a spike.
2. Search logs for GC pause, OutOfMemoryError and OOMKilled.
3. Look back several hours for configuration changes that remove bounds on caches or buffers (max_entries, max_size set to 0 or unbounded).

## Mitigation
- Revert the configuration that removed the bound, then let the service restart.
- A restart alone reclaims memory for a while; the leak returns.
