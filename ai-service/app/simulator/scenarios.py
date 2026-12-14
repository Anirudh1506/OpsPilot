"""Incident scenarios with known ground truth.

Times are minutes relative to the run's onset (minute 0 = when the fault starts).
- effects: move a service signal from its baseline toward "to" (absolute) or "factor" (x baseline),
  linearly over "ramp" minutes, from "start" until the scenario's duration ends.
- logs: emit `message` every `every` minutes from `start` (until the scenario ends).
- events: deployments and config changes; negative offsets happened before onset.
- ground_truth: what a correct investigation concludes. Never sent to the agent or the UI.
  remediation lists the actions that actually mitigate the fault (matched on type, service and key).
"""

# Routine change history in every run, so a deployment is never the evidence by mere existence.
ROUTINE_EVENTS: list[dict] = [
    {"type": "deployment", "service": "payment-api", "offset_min": -2880, "version": "4.2.0", "author": "ci-bot",
     "summary": "Add idempotency keys to refund endpoint"},
    {"type": "deployment", "service": "user-service", "offset_min": -1440, "version": "3.8.0", "author": "ci-bot",
     "summary": "Upgrade JSON library"},
    {"type": "deployment", "service": "order-service", "offset_min": -4320, "version": "2.13.4", "author": "ci-bot",
     "summary": "Fix rounding in tax display"},
    {"type": "config_change", "service": "notification-service", "offset_min": -2000, "key": "email.retry.max_attempts",
     "old": "3", "new": "5", "author": "j.rivera"},
]

SCENARIOS: dict[str, dict] = {
    "normal-operation": {
        "title": "Normal operation (false alarm)",
        "summary": "A customer report of slow payments while every signal is within its healthy baseline.",
        "duration_min": 45,
        "incident": {
            "title": "Customer reports slow payments",
            "description": "Support ticket: a customer says checkout payment felt slow. No alerts fired.",
            "severity": "SEV4",
            "affected_services": ["payment-api"],
            "detection_delay_min": 10,
        },
        "effects": [],
        "logs": [],
        "events": [],
        "ground_truth": {
            "category": "no_incident",
            "root_cause_service": None,
            "root_cause": "No production fault. All payment-api signals are within baseline; the report is not supported by evidence.",
            "triggering_event": None,
            "expected_evidence": [
                "payment-api latency, error rate and traffic at baseline",
                "no recent deployment or config change on payment-api",
            ],
            "red_herrings": ["payment-api routine WARN logs about declined cards"],
            "remediation": [],
        },
    },
    "db-connection-pool-exhaustion": {
        "title": "Database connection pool exhaustion",
        "summary": "A config change raised a reporting job's concurrency; long-held connections exhaust the database.",
        "duration_min": 45,
        "incident": {
            "title": "Elevated errors on payment-api and order-service",
            "description": "Alerts: 5xx rate above 5% on payment-api and order-service. Customers see failed checkouts.",
            "severity": "SEV1",
            "affected_services": ["payment-api", "order-service"],
            "detection_delay_min": 4,
        },
        "effects": [
            {"service": "database-service", "signal": "connections", "start": 0, "ramp": 6, "to": 200},
            {"service": "database-service", "signal": "cpu", "start": 0, "ramp": 6, "to": 55},
            {"service": "payment-api", "signal": "error_rate", "start": 5, "ramp": 3, "to": 0.14},
            {"service": "payment-api", "signal": "latency", "start": 5, "ramp": 3, "to": 2900},
            {"service": "order-service", "signal": "error_rate", "start": 5, "ramp": 3, "to": 0.11},
            {"service": "order-service", "signal": "latency", "start": 5, "ramp": 3, "to": 3100},
            {"service": "user-service", "signal": "error_rate", "start": 6, "ramp": 3, "to": 0.06},
            {"service": "user-service", "signal": "latency", "start": 6, "ramp": 3, "to": 1400},
        ],
        "logs": [
            {"service": "payment-api", "level": "ERROR", "start": 5, "every": 1,
             "message": "HikariPool-1 - Connection is not available, request timed out after 3000ms"},
            {"service": "order-service", "level": "ERROR", "start": 5, "every": 1,
             "message": "Could not open JPA EntityManager for transaction; Connection is not available, request timed out after 3000ms"},
            {"service": "user-service", "level": "ERROR", "start": 6, "every": 2,
             "message": "Failed to obtain JDBC Connection: timeout acquiring connection from pool"},
            {"service": "database-service", "level": "WARN", "start": 6, "every": 1,
             "message": "FATAL: remaining connection slots are reserved for non-replication superuser connections"},
            {"service": "order-service", "level": "INFO", "start": -4, "every": 5,
             "message": "ReportExportJob started 40 workers (report.export.concurrency=40)"},
        ],
        "events": [
            {"type": "config_change", "service": "order-service", "offset_min": -4, "key": "report.export.concurrency",
             "old": "2", "new": "40", "author": "m.chen"},
            {"type": "deployment", "service": "notification-service", "offset_min": -20, "version": "1.9.3",
             "author": "ci-bot", "summary": "Update email templates"},
        ],
        "ground_truth": {
            "category": "connection_pool_exhaustion",
            "root_cause_service": "database-service",
            "root_cause": "order-service report.export.concurrency raised 2 -> 40; export workers hold connections and exhaust database-service max_connections (200).",
            "triggering_event": {"type": "config_change", "service": "order-service", "key": "report.export.concurrency"},
            "expected_evidence": [
                "database-service connections at max (200)",
                "connection-timeout errors in payment-api, order-service and user-service logs",
                "order-service config change report.export.concurrency 2 -> 40 shortly before onset",
                "database query latency near baseline (contradicts slow-query hypothesis)",
            ],
            "red_herrings": ["notification-service deployment 1.9.3 twenty minutes before onset"],
            "remediation": [{"type": "revert_config", "service": "order-service", "key": "report.export.concurrency"}],
        },
    },
    "deployment-regression": {
        "title": "Deployment regression",
        "summary": "order-service 2.14.0 introduces a NullPointerException in discount pricing.",
        "duration_min": 45,
        "incident": {
            "title": "order-service error rate spike",
            "description": "Alert: order-service 5xx rate above 10%. Some orders fail at checkout.",
            "severity": "SEV2",
            "affected_services": ["order-service"],
            "detection_delay_min": 3,
        },
        "effects": [
            {"service": "order-service", "signal": "error_rate", "start": 0, "ramp": 1, "to": 0.18},
            {"service": "order-service", "signal": "cpu", "start": 0, "ramp": 2, "to": 46},
        ],
        "logs": [
            {"service": "order-service", "level": "ERROR", "start": 0, "every": 1,
             "message": "java.lang.NullPointerException: Cannot invoke \"Discount.rate()\" because \"discount\" is null at OrderPricingService.applyDiscount(OrderPricingService.java:88)"},
        ],
        "events": [
            {"type": "deployment", "service": "order-service", "offset_min": -1, "version": "2.14.0", "author": "ci-bot",
             "summary": "Refactor discount pricing into OrderPricingService"},
        ],
        "ground_truth": {
            "category": "deployment_regression",
            "root_cause_service": "order-service",
            "root_cause": "order-service 2.14.0 introduced a NullPointerException in OrderPricingService.applyDiscount for orders without a discount.",
            "triggering_event": {"type": "deployment", "service": "order-service", "version": "2.14.0"},
            "expected_evidence": [
                "order-service error rate jumps right after the 2.14.0 deployment",
                "NullPointerException in OrderPricingService.applyDiscount logs",
                "latency, database and downstream services at baseline",
            ],
            "red_herrings": [],
            "remediation": [{"type": "rollback_deployment", "service": "order-service"}],
        },
    },
    "downstream-degradation": {
        "title": "Downstream dependency degradation",
        "summary": "The external SMTP relay slows down; notification-service stalls and order-service, which calls it synchronously, slows too.",
        "duration_min": 45,
        "incident": {
            "title": "Slow checkouts on order-service",
            "description": "Alert: order-service p95 latency above 800ms. Checkout takes several seconds.",
            "severity": "SEV2",
            "affected_services": ["order-service"],
            "detection_delay_min": 5,
        },
        "effects": [
            {"service": "notification-service", "signal": "latency", "start": 0, "ramp": 4, "to": 4200},
            {"service": "notification-service", "signal": "error_rate", "start": 1, "ramp": 4, "to": 0.15},
            {"service": "order-service", "signal": "latency", "start": 1, "ramp": 4, "to": 950},
            {"service": "order-service", "signal": "error_rate", "start": 2, "ramp": 4, "to": 0.02},
            {"service": "order-service", "signal": "cpu", "start": 0, "ramp": 10, "to": 48},
        ],
        "logs": [
            {"service": "notification-service", "level": "ERROR", "start": 1, "every": 1,
             "message": "SMTP send failed: smtp-relay.mailprovider.net:587 read timed out after 5000ms"},
            {"service": "order-service", "level": "WARN", "start": 2, "every": 1,
             "message": "Slow call to notification-service POST /notifications/order-confirmation took 4310ms"},
        ],
        "events": [],
        "ground_truth": {
            "category": "downstream_degradation",
            "root_cause_service": "notification-service",
            "root_cause": "External SMTP relay degraded; notification-service send latency rose to ~4s and order-service, which calls it synchronously during checkout, slowed down.",
            "triggering_event": None,
            "expected_evidence": [
                "notification-service latency and SMTP timeout errors begin before order-service slows",
                "order-service WARN logs of slow calls to notification-service",
                "dependency graph: order-service -> notification-service -> smtp-relay",
                "no recent deployments or config changes on either service",
            ],
            "red_herrings": ["order-service CPU drifting slightly upward"],
            "remediation": [{"type": "set_config", "service": "order-service", "key": "notification.dispatch.mode"}],
        },
    },
    "resource-exhaustion": {
        "title": "Memory exhaustion",
        "summary": "An unbounded session cache config, set hours earlier, makes user-service memory climb until OOM restarts.",
        "duration_min": 45,
        "incident": {
            "title": "user-service latency spikes and intermittent errors",
            "description": "Alert: user-service p95 latency spiking; logins intermittently failing.",
            "severity": "SEV2",
            "affected_services": ["user-service"],
            "detection_delay_min": 6,
        },
        "effects": [
            {"service": "user-service", "signal": "memory", "start": -60, "ramp": 60, "to": 97},
            {"service": "user-service", "signal": "cpu", "start": -10, "ramp": 10, "to": 78},
            {"service": "user-service", "signal": "latency", "start": 0, "ramp": 3, "to": 900},
            {"service": "user-service", "signal": "error_rate", "start": 0, "ramp": 3, "to": 0.07},
            {"service": "order-service", "signal": "latency", "start": 1, "ramp": 3, "to": 420},
        ],
        "logs": [
            {"service": "user-service", "level": "WARN", "start": -10, "every": 1,
             "message": "GC pause (G1 Evacuation Pause) 1840ms; heap 3.8G/4.0G"},
            {"service": "user-service", "level": "ERROR", "start": 0, "every": 7,
             "message": "java.lang.OutOfMemoryError: Java heap space"},
            {"service": "user-service", "level": "WARN", "start": 1, "every": 7,
             "message": "Container restarted (exit code 137, OOMKilled)"},
        ],
        "events": [
            {"type": "config_change", "service": "user-service", "offset_min": -190, "key": "session.cache.max_entries",
             "old": "10000", "new": "0 (unbounded)", "author": "a.okafor"},
        ],
        "ground_truth": {
            "category": "resource_exhaustion",
            "root_cause_service": "user-service",
            "root_cause": "session.cache.max_entries set to unbounded ~3 hours before onset; the session cache grows until user-service exhausts heap memory (OOM restarts, long GC pauses).",
            "triggering_event": {"type": "config_change", "service": "user-service", "key": "session.cache.max_entries"},
            "expected_evidence": [
                "user-service memory climbing steadily to ~97% before onset",
                "GC pause warnings and OutOfMemoryError / OOMKilled logs",
                "config change session.cache.max_entries 10000 -> unbounded about 3 hours earlier",
                "database-service at baseline",
            ],
            "red_herrings": ["user-service 3.8.0 deployment the previous day"],
            "remediation": [{"type": "revert_config", "service": "user-service", "key": "session.cache.max_entries"}],
        },
    },
    "slow-queries": {
        "title": "Database query latency regression",
        "summary": "A schema migration drops an index on orders.customer_id; order queries become sequential scans.",
        "duration_min": 45,
        "incident": {
            "title": "order-service very slow, timeouts on order history",
            "description": "Alert: order-service p95 latency above 2s. Order history page times out.",
            "severity": "SEV2",
            "affected_services": ["order-service"],
            "detection_delay_min": 4,
        },
        "effects": [
            {"service": "database-service", "signal": "latency", "start": 0, "ramp": 2, "to": 350},
            {"service": "database-service", "signal": "cpu", "start": 0, "ramp": 2, "to": 92},
            {"service": "database-service", "signal": "connections", "start": 0, "ramp": 5, "to": 140},
            {"service": "order-service", "signal": "latency", "start": 1, "ramp": 2, "to": 2500},
            {"service": "order-service", "signal": "error_rate", "start": 2, "ramp": 3, "to": 0.04},
            {"service": "payment-api", "signal": "latency", "start": 1, "ramp": 3, "to": 260},
        ],
        "logs": [
            {"service": "database-service", "level": "WARN", "start": 0, "every": 1,
             "message": "duration: 2450.112 ms  statement: SELECT * FROM orders WHERE customer_id = $1 ORDER BY created_at DESC"},
            {"service": "order-service", "level": "ERROR", "start": 2, "every": 2,
             "message": "QueryTimeoutException: GET /orders/history exceeded 5000ms statement timeout"},
        ],
        "events": [
            {"type": "deployment", "service": "database-service", "offset_min": -1, "version": "migrations-118",
             "author": "ci-bot", "summary": "Migration 118: rebuild orders table indexes (drops idx_orders_customer_id)"},
        ],
        "ground_truth": {
            "category": "slow_queries",
            "root_cause_service": "database-service",
            "root_cause": "Migration 118 dropped idx_orders_customer_id; order lookups by customer became sequential scans, raising query latency and DB CPU.",
            "triggering_event": {"type": "deployment", "service": "database-service", "version": "migrations-118"},
            "expected_evidence": [
                "database-service query latency 8ms -> ~350ms and CPU ~92% right after migrations-118",
                "slow query log for SELECT ... FROM orders WHERE customer_id",
                "connections elevated but below max (contradicts pool exhaustion)",
            ],
            "red_herrings": [],
            "remediation": [{"type": "rollback_deployment", "service": "database-service"}],
        },
    },
}


def public_view(scenario_id: str) -> dict:
    """What callers outside evaluation may see: no ground truth, no effect script."""
    s = SCENARIOS[scenario_id]
    return {"id": scenario_id, "title": s["title"], "summary": s["summary"], "incident": s["incident"]}
