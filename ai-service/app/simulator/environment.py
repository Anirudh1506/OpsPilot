"""The simulated production estate: services, their healthy baselines and their dependencies."""

# Per-minute healthy baselines. For database-service, requests are queries and latency is query latency.
SERVICES: dict[str, dict[str, float]] = {
    "payment-api": {"rpm": 1200, "error_rate": 0.002, "latency": 120, "cpu": 35, "memory": 55},
    "user-service": {"rpm": 2500, "error_rate": 0.001, "latency": 45, "cpu": 30, "memory": 50},
    "order-service": {"rpm": 900, "error_rate": 0.003, "latency": 180, "cpu": 40, "memory": 60},
    "notification-service": {"rpm": 400, "error_rate": 0.002, "latency": 250, "cpu": 20, "memory": 45},
    "database-service": {"rpm": 6000, "error_rate": 0.0005, "latency": 8, "cpu": 45, "memory": 70, "connections": 60},
}

DB_MAX_CONNECTIONS = 200

# service -> services it calls. "smtp-relay" is external and not simulated itself.
DEPENDENCIES: dict[str, list[str]] = {
    "payment-api": ["database-service"],
    "user-service": ["database-service"],
    "order-service": ["payment-api", "user-service", "notification-service", "database-service"],
    "notification-service": ["smtp-relay"],
    "database-service": [],
}

# Which baseline key backs each logical metric from metrics_catalog.
METRIC_SOURCES: dict[str, str] = {
    "latency": "latency",
    "cpu_utilization": "cpu",
    "memory_utilization": "memory",
    "db_connections": "connections",
}
