---
id: runbook/deployment-regression
type: runbook
title: Error spike after a deployment
services: [order-service, payment-api, user-service, notification-service]
category: deployment_regression
version: "5"
remediation:
  - {type: rollback_deployment, target: triggering_change, description: Roll back to the previous version}
---
# Error spike after a deployment

## Symptoms
- A single service's error rate jumps within minutes of a deployment of that service.
- New exception types appear in its logs (NullPointerException, ClassCastException, IllegalStateException).
- Other services and the database stay healthy.

## Diagnosis
1. List deployments for the affected service in the last few hours.
2. Compare the error-rate onset with the deployment time: a regression starts within 0-10 minutes of the rollout.
3. Search the service logs for ERROR entries and new exception signatures that are absent before the deployment.
4. Rule out shared causes: database-service and downstream dependencies should be healthy.

## Mitigation
- Roll back the service to the previous version. This is the fastest safe fix.
- Open a bug with the exception and stack frame; do not roll forward under pressure.
