---
id: service/payment-api
type: service_doc
title: payment-api
services: [payment-api]
version: "1"
---
# payment-api

## Overview
Authorizes card payments and refunds for checkout. Spring Boot, HikariCP pool (max 30 connections) against database-service.
Normal traffic about 1200 requests/min, latency about 120 ms, error rate about 0.2% (mostly card declines, logged as WARN).

## Dependencies
Calls database-service. Called by order-service during checkout.

## Known failure modes
- Pool timeouts ("HikariPool-1 - Connection is not available") when database-service is out of connections.
- WARN "Card declined: insufficient funds" is normal business noise, not an error.
