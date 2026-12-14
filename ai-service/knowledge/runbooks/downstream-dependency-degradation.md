---
id: runbook/downstream-dependency-degradation
type: runbook
title: Slow downstream dependency (notification-service and SMTP relay)
services: [order-service, notification-service]
category: downstream_degradation
version: "2"
remediation:
  - {type: set_config, service: order-service, key: notification.dispatch.mode, value: async, description: Switch order confirmation emails to asynchronous dispatch so checkout no longer waits on notification-service}
---
# Slow downstream dependency

## Symptoms
- order-service latency rises (checkout takes seconds) but its own code paths and the database look normal.
- order-service logs "Slow call to notification-service".
- notification-service latency and errors rise first; its logs show "SMTP send failed ... read timed out".

## Diagnosis
1. Get order-service dependencies; check each dependency's health and latency.
2. Find which dependency degraded first: the root cause's onset precedes the caller's.
3. For notification-service, SMTP timeouts point to the external relay (smtp-relay), which we do not operate.
4. Confirm there were no recent deployments or config changes on order-service or notification-service.

## Mitigation
- Set notification.dispatch.mode=async on order-service. Confirmation emails are queued and sent later; checkout stops waiting on SMTP.
- Open a ticket with the mail provider. Revert to sync dispatch once the relay recovers.
