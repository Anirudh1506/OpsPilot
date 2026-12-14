---
id: service/database-service
type: service_doc
title: database-service
services: [database-service]
version: "3"
---
# database-service

## Overview
Shared PostgreSQL cluster for payment-api, user-service and order-service. max_connections=200; normal usage about 60 connections.
Normal query latency about 8 ms at about 6000 queries/min; CPU about 45%.
Schema changes ship as deployments named migrations-NNN.

## Known failure modes
- Connection exhaustion: connections pinned at 200, "remaining connection slots are reserved" in logs, normal query latency.
- Missing index after a migration: query latency in the hundreds of ms, CPU near 90%, slow query log entries, connections elevated but below max.
