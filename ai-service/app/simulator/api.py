import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel

from app import db
from app.observability import log_event
from app.security import require_internal_token
from app.simulator import store
from app.simulator.environment import DEPENDENCIES, SERVICES
from app.simulator.scenarios import SCENARIOS, public_view

router = APIRouter(prefix="/internal/simulator", dependencies=[Depends(require_internal_token)])


class CreateRunRequest(BaseModel):
    organization_id: uuid.UUID
    scenario_id: str
    onset_at: AwareDatetime | None = None  # default: 30 minutes ago, so the incident is in progress


class SuggestedIncident(BaseModel):
    title: str
    description: str
    severity: Literal["SEV1", "SEV2", "SEV3", "SEV4"]
    affected_services: list[str]
    started_at: datetime


class RunResponse(BaseModel):
    id: uuid.UUID
    scenario_id: str
    onset_at: datetime
    incident: SuggestedIncident


@router.get("/scenarios")
def list_scenarios() -> list[dict]:
    return [public_view(sid) for sid in SCENARIOS]


@router.get("/services")
def list_services() -> list[dict]:
    return [{"name": name, "dependencies": DEPENDENCIES[name]} for name in SERVICES]


@router.post("/runs", status_code=201)
def create_run(body: CreateRunRequest) -> RunResponse:
    if body.scenario_id not in SCENARIOS:
        raise HTTPException(status_code=404, detail=f"unknown scenario: {body.scenario_id}")
    onset = (body.onset_at or datetime.now(UTC) - timedelta(minutes=30)).astimezone(UTC).replace(second=0, microsecond=0)
    with db.connect() as conn:
        run = store.create_run(conn, body.organization_id, body.scenario_id, onset)
    log_event("simulation_run_created", run_id=run["id"], scenario_id=body.scenario_id, organization_id=body.organization_id)
    incident = SCENARIOS[body.scenario_id]["incident"]
    return RunResponse(
        id=run["id"], scenario_id=body.scenario_id, onset_at=onset,
        incident=SuggestedIncident(
            title=incident["title"], description=incident["description"], severity=incident["severity"],
            affected_services=incident["affected_services"],
            started_at=onset + timedelta(minutes=incident["detection_delay_min"]),
        ),
    )
