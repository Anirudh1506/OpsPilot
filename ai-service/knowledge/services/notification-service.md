---
id: service/notification-service
type: service_doc
title: notification-service
services: [notification-service]
version: "1"
---
# notification-service

## Overview
Sends transactional email through the external SMTP relay smtp-relay.mailprovider.net:587 (operated by the mail provider, not by us).
Normal latency about 250 ms; SMTP read timeout 5000 ms; retries configured by email.retry.max_attempts.

## Dependencies
Calls smtp-relay (external). Called by order-service.

## Known failure modes
- Relay slowness shows up as "SMTP send failed ... read timed out" and propagates to order-service checkout latency when dispatch is synchronous.
