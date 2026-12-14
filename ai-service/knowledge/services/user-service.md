---
id: service/user-service
type: service_doc
title: user-service
services: [user-service]
version: "1"
---
# user-service

## Overview
Login, sessions and profiles. JVM with a 4 GB heap and an in-memory session cache bounded by session.cache.max_entries (default 10000).
Normal traffic about 2500 requests/min, latency about 45 ms, memory about 50%.

## Dependencies
Calls database-service. Called by order-service.

## Known failure modes
- Unbounded session cache (session.cache.max_entries=0) grows until OutOfMemoryError and OOMKilled restarts.
- WARN "Login failed: invalid password" is user error, not an incident signal.
