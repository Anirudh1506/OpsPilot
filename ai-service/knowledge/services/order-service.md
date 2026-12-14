---
id: service/order-service
type: service_doc
title: order-service
services: [order-service]
version: "2"
---
# order-service

## Overview
Checkout orchestration and order history. Normal traffic about 900 requests/min, latency about 180 ms.
Runs a nightly ReportExportJob whose parallelism is report.export.concurrency (default 2); each worker holds a database connection for the length of the export.

## Dependencies
Calls payment-api, user-service, notification-service (synchronously, for order confirmation emails, unless notification.dispatch.mode=async) and database-service.

## Known failure modes
- Checkout slows when any synchronous dependency slows; check dependencies before order-service itself.
- Raising report.export.concurrency can exhaust database connections for every service.
