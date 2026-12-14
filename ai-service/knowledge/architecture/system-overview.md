---
id: architecture/system-overview
type: architecture
title: Checkout platform architecture
services: [payment-api, user-service, order-service, notification-service, database-service]
version: "4"
---
# Checkout platform architecture

## Request flow
A checkout request hits order-service, which calls user-service (session check), payment-api (authorization) and
notification-service (order confirmation email), and reads and writes orders in database-service.

## Dependency graph
- order-service -> payment-api, user-service, notification-service, database-service
- payment-api -> database-service
- user-service -> database-service
- notification-service -> smtp-relay (external)

## Blast radius
database-service is shared: a fault there degrades payment-api, user-service and order-service together.
A fault in notification-service or user-service mainly shows up as order-service latency.

## Telemetry
Every service emits request_count, error_count, latency, cpu_utilization and memory_utilization per minute.
database-service also emits db_connections. Logs are structured with level and message.
