"""Typed contracts for the AI Agent Orchestration Engine."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class AgentOperatingMode(StrEnum):
    DETERMINISTIC = "deterministic"
    LLM_ASSISTED = "llm_assisted"


class AgentIntent(StrEnum):
    PRIORITY_ASSESSMENT = "priority_assessment"
    HEALTH_BURDEN_LOCAL = "health_burden_local"
    HEALTH_BURDEN_REGIONAL = "health_burden_regional"
    HEALTH_BURDEN_COUNTRY = "health_burden_country"
    INDICATORS_LIST = "indicators_list"
    DATA_GAPS = "data_gaps"
    ACCESSIBILITY_GAPS = "accessibility_gaps"
    RESOURCE_PLANNING = "resource_planning"
    LIMITATIONS_AND_RELIABILITY = "limitations_and_reliability"
    WEIGHT_SCENARIO = "weight_scenario"
    TREND_ANALYSIS = "trend_analysis"
    GENERAL_OVERVIEW = "general_overview"


class AgentToolCallRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_name: str
    arguments: dict[str, object] = Field(default_factory=dict)
    read_only: bool = True
    status: str
    summary: str


class AgentEvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str
    geographic_level: str
    classification: str
    value_summary: str
    source_reference: str
    uncertainty_or_note: str | None = None


class AgentSessionContext(BaseModel):
    """Session-scoped conversation memory (non-persistent)."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=120)
    study_area_id: str | None = None
    geographic_level: str = "study_area"
    threshold_minutes: int = 30
    last_intent: AgentIntent | None = None
    retrieved_indicators: list[str] = Field(default_factory=list)
    objective: str | None = None
    history: list[dict[str, str]] = Field(default_factory=list)


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, min_length=1, max_length=120)
    study_area_id: str | None = Field(default=None, max_length=120)
    geographic_level: str | None = Field(default=None, max_length=40)
    threshold_minutes: int | None = Field(default=None, gt=0, le=360)


class AgentChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    study_area_id: str | None
    geographic_level: str
    intent: AgentIntent
    operating_mode: AgentOperatingMode
    fallback_notice: str | None = None
    answer: str
    tool_calls: tuple[AgentToolCallRecord, ...] = ()
    evidence: tuple[AgentEvidenceItem, ...] = ()
    source_references: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    responded_at: datetime
