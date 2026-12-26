"""API endpoints for the HealthReach AI deterministic & optional-LLM Agent."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.agent.llm_adapter import llm_is_configured
from app.agent.orchestrator import run_agent_turn
from app.agent.registry import AGENT_TOOL_REGISTRY
from app.agent.schemas import AgentChatRequest, AgentChatResponse, AgentOperatingMode
from app.auth.dependencies import require_principal
from app.auth.models import Principal
from app.auth.store import create_agent_session, reset_agent_session

REQUIRE_PRINCIPAL = Depends(require_principal)

router = APIRouter(prefix="/api/agent", tags=["agent"])


class AgentStatusResponse(BaseModel):
    operating_mode: AgentOperatingMode
    llm_configured: bool
    tool_count: int


class AgentToolInfo(BaseModel):
    name: str
    description: str
    category: str
    read_only: bool


@router.get("/status", response_model=AgentStatusResponse)
def get_agent_status() -> AgentStatusResponse:
    configured = llm_is_configured()
    return AgentStatusResponse(
        operating_mode=(
            AgentOperatingMode.LLM_ASSISTED if configured else AgentOperatingMode.DETERMINISTIC
        ),
        llm_configured=configured,
        tool_count=len(AGENT_TOOL_REGISTRY),
    )


@router.get("/tools", response_model=list[AgentToolInfo])
def list_agent_tools() -> list[AgentToolInfo]:
    return [
        AgentToolInfo(
            name=spec.name,
            description=spec.description,
            category=spec.category,
            read_only=spec.read_only,
        )
        for spec in AGENT_TOOL_REGISTRY.values()
    ]


@router.post("/chat", response_model=AgentChatResponse)
def post_agent_chat(
    request: AgentChatRequest,
    principal: Principal = REQUIRE_PRINCIPAL,
) -> AgentChatResponse:
    try:
        return run_agent_turn(request, principal)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/reset")
def post_agent_reset(
    session_id: str | None = Query(default=None, max_length=120),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, str]:
    resolved = session_id or create_agent_session(principal)
    if not reset_agent_session(resolved, principal):
        raise HTTPException(
            status_code=404,
            detail="Agent session is unknown or not owned by the authenticated principal.",
        )
    return {"status": "reset", "session_id": resolved}
