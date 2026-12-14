import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from app import budget, memory
from app.investigation import runner
from app.llm import default_provider_name
from app.security import require_internal_token
from app.tools import ServiceName

router = APIRouter(prefix="/internal", dependencies=[Depends(require_internal_token)])


class IncidentIn(BaseModel):
    id: uuid.UUID
    title: Annotated[str, Field(max_length=200)]
    description: Annotated[str, Field(max_length=5000)] = ""
    severity: Literal["SEV1", "SEV2", "SEV3", "SEV4"]
    affected_services: Annotated[list[ServiceName], Field(min_length=1, max_length=5)]
    detected_at: AwareDatetime


class StartRequest(BaseModel):
    organization_id: uuid.UUID
    incident: IncidentIn
    token_budget: Annotated[int, Field(ge=budget.MIN_BUDGET, le=budget.MAX_BUDGET)] = 60_000
    memory_strategy: Literal["none", "flat", "hierarchical", "banyan"] = "banyan"
    provider: Literal["anthropic", "heuristic"] | None = None


class Decision(BaseModel):
    action_id: uuid.UUID
    approved: bool
    decided_by: Annotated[str, Field(max_length=200)]
    reason: Annotated[str, Field(max_length=2000)] = ""


class DecisionsRequest(BaseModel):
    organization_id: uuid.UUID
    decisions: Annotated[list[Decision], Field(min_length=1, max_length=20)]


@router.post("/investigations", status_code=202)
def start(body: StartRequest) -> dict:
    incident = body.incident.model_dump(mode="json")
    request = {"token_budget": body.token_budget, "memory_strategy": body.memory_strategy,
               "provider": body.provider or default_provider_name()}
    iid = runner.start(str(body.organization_id), incident, request)
    return {"id": iid, "status": "QUEUED", **request}


@router.get("/investigations/{investigation_id}")
def get(investigation_id: uuid.UUID, organization_id: uuid.UUID) -> dict:
    inv = runner.get(str(investigation_id), str(organization_id))
    if inv is None:
        raise HTTPException(404, "investigation not found")
    return inv


@router.post("/investigations/{investigation_id}/decisions", status_code=202)
def decide(investigation_id: uuid.UUID, body: DecisionsRequest) -> dict:
    try:
        runner.resume(str(investigation_id), str(body.organization_id),
                      [{**d.model_dump(mode="json")} for d in body.decisions])
    except KeyError:
        raise HTTPException(404, "investigation not found")
    except runner.InvalidState as e:
        raise HTTPException(409, str(e))
    return {"id": str(investigation_id), "status": "QUEUED"}


@router.post("/investigations/{investigation_id}/cancel")
def cancel(investigation_id: uuid.UUID, organization_id: uuid.UUID) -> dict:
    if not runner.cancel(str(investigation_id), str(organization_id)):
        raise HTTPException(409, "investigation is not active")
    return {"id": str(investigation_id), "status": "CANCELLED"}


@router.get("/memory/stats")
def memory_stats(organization_id: uuid.UUID) -> dict:
    return memory.stats(str(organization_id))


@router.get("/config")
def config() -> dict:
    """What the AI service will use, for the system status view. Never includes secrets."""
    import os
    from app import rag
    from app.mcp_server import transport
    return {"default_provider": default_provider_name(), "embedder": rag.embedder().name, "tool_transport": transport(),
            "anthropic_key_configured": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "budget_tiers": budget.TIERS, "budget_range": [budget.MIN_BUDGET, budget.MAX_BUDGET]}
