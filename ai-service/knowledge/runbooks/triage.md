---
id: runbook/triage
type: runbook
title: First 10 minutes of any incident
services: [payment-api, user-service, order-service, notification-service, database-service]
category: triage
version: "7"
remediation: []
---
# First 10 minutes of any incident

## Establish impact
- Which services are degraded right now? Check service health for all services.
- Is the report backed by telemetry? A customer complaint with every signal at baseline may be a false alarm; confirm before paging more people.

## Find what changed
- List deployments and configuration changes in the last 24 hours. Most incidents follow a change.
- A change is suspicious only if its timing and service match the symptoms. Routine changes days earlier are rarely the cause.

## Follow the dependencies
- Symptoms often appear in a caller while the cause is in a dependency. Check the dependency graph and which service degraded first.

## Do not
- Do not restart services blindly: a restart destroys evidence and rarely fixes the cause.
