import os

# Tests never touch the dev database. Must be set before app modules read the environment.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql://opspilot:opspilot@localhost:5432/opspilot_test")
os.environ["INTERNAL_API_TOKEN"] = "test-internal-token"
os.environ.pop("ANTHROPIC_API_KEY", None)  # tests never call a paid API
os.environ.pop("VOYAGE_API_KEY", None)
os.environ["OPSPILOT_TOOL_TRANSPORT"] = "local"

import uuid  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def prepared_db():
    """Migrated schema and ingested knowledge in the test database; investigation runner ready."""
    from app import db, migrate, rag
    from app.investigation import runner
    with db.connect() as conn:
        migrate.migrate(conn)
    rag.ingest()
    runner.init()
    yield
    runner.close()


def scenario_incident(scenario_id: str, onset_minutes_ago: int = 30) -> tuple[str, dict]:
    """A fresh organization with one run of the scenario, and the incident its alert would open."""
    from app import db
    from app.simulator import store
    from app.simulator.scenarios import SCENARIOS
    org = str(uuid.uuid4())
    onset = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=onset_minutes_ago)
    with db.connect() as conn:
        store.create_run(conn, org, scenario_id, onset)
    inc = SCENARIOS[scenario_id]["incident"]
    return org, {"id": str(uuid.uuid4()), "title": inc["title"], "description": inc["description"], "severity": inc["severity"],
                 "affected_services": inc["affected_services"],
                 "detected_at": (onset + timedelta(minutes=inc["detection_delay_min"])).isoformat()}
