# Maps OpsPilot's logical metric names to CloudWatch metric definitions.
# "source" separates metrics the app publishes from infrastructure telemetry,
# because the two fail differently: a missing app metric can itself be a signal,
# but missing infra metrics often just mean that monitoring isn't configured.
# "logical_name" repeats the key so an entry stays self-describing once it has
# been passed on without its key (into a normalized datapoint, a Mongo doc, etc.).

METRICS_CATALOG: dict[str, dict[str, str]] = {
    "request_count": {
        "logical_name": "request_count",
        "source": "application",
        "namespace": "OpsPilot/Services",
        "metric_name": "RequestCount",
        "statistic": "Sum",  # counts add up within a period
        "unit": "Count",
    },
    "error_count": {
        "logical_name": "error_count",
        "source": "application",
        "namespace": "OpsPilot/Services",
        "metric_name": "ErrorCount",
        "statistic": "Sum",
        "unit": "Count",
    },
    "latency": {
        "logical_name": "latency",
        "source": "application",
        "namespace": "OpsPilot/Services",
        "metric_name": "Latency",
        # Average hides tail latency. Switch to p95/p99 once the simulator
        # publishes distributions (Values/Counts), not single values.
        "statistic": "Average",
        "unit": "Milliseconds",
    },
    "cpu_utilization": {
        "logical_name": "cpu_utilization",
        # Custom namespace that simulates infrastructure telemetry, kept apart
        # from app metrics. Native AWS/ECS would need ClusterName + ServiceName.
        "source": "infrastructure",
        "namespace": "OpsPilot/Infrastructure",
        "metric_name": "CPUUtilization",
        "statistic": "Average",
        "unit": "Percent",
    },
    "memory_utilization": {
        "logical_name": "memory_utilization",
        "source": "infrastructure",
        "namespace": "OpsPilot/Infrastructure",
        "metric_name": "MemoryUtilization",
        "statistic": "Average",
        "unit": "Percent",
    },
    "db_connections": {
        "logical_name": "db_connections",
        "source": "infrastructure",
        "namespace": "OpsPilot/Database",
        "metric_name": "DatabaseConnections",
        # Maximum, not Average: exhaustion is a ceiling being hit, which an average smooths away.
        "statistic": "Maximum",
        "unit": "Count",
    },
}


def dimensions_for(service_name: str) -> list[dict[str, str]]:
    # Dimensions are part of a metric's identity: they must match exactly what
    # was published, or CloudWatch returns no data (and no error).
    return [{"Name": "ServiceName", "Value": service_name}]
