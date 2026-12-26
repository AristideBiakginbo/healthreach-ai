"""Deterministic-first AI Agent Orchestration Engine for HealthReach AI."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import cast

from app.agent.llm_adapter import llm_is_configured, synthesize_with_optional_llm
from app.agent.registry import (
    AGENT_TOOL_REGISTRY,
    PriorityScenarioComparisonResult,
    dispatch_agent_tool,
)
from app.agent.schemas import (
    AgentChatRequest,
    AgentChatResponse,
    AgentEvidenceItem,
    AgentIntent,
    AgentOperatingMode,
    AgentSessionContext,
    AgentToolCallRecord,
)
from app.auth.models import Principal
from app.auth.store import (
    can_access_study_area,
    create_agent_session,
    get_agent_session,
    reset_agent_session,
    save_agent_session,
)
from app.config import get_settings
from app.data_engineering.catalog import get_study_area, list_catalog, list_study_areas
from app.health_burden.agent_tools import CombinedBurdenAccessibilityResult
from app.health_burden.catalog import list_indicators
from app.health_burden.schemas import (
    HealthBurdenContextResponse,
    HealthDataGapReport,
    IndicatorListResponse,
    ServiceAvailability,
    TemporalTrendResponse,
)
from app.priority.schemas import (
    HealthPriorityResult,
    PrioritySensitivityResult,
    PriorityWeights,
)
from app.ui.study_area_selection import select_default_study_area

_THRESHOLD_RE = re.compile(r"\b(15|30|45|60|90|120)\s*(?:min|minute|minutes)\b", re.I)


def get_or_create_session(
    session_id: str | None,
    principal: Principal,
) -> AgentSessionContext:
    resolved = session_id or create_agent_session(principal)
    payload = get_agent_session(resolved, principal)
    if payload is None:
        raise ValueError("Agent session is unknown or not owned by the authenticated principal.")
    return AgentSessionContext.model_validate(payload)


def reset_session(session_id: str, principal: Principal) -> AgentSessionContext:
    if not reset_agent_session(session_id, principal):
        raise ValueError("Agent session is unknown or not owned by the authenticated principal.")
    payload = get_agent_session(session_id, principal)
    assert payload is not None
    return AgentSessionContext.model_validate(payload)


def _resolve_study_area_id(
    requested_id: str | None,
    message: str,
    session: AgentSessionContext,
) -> str | None:
    areas = tuple(list_study_areas())
    if not areas:
        return None
    if requested_id:
        match = next((a for a in areas if a.study_area_id == requested_id), None)
        if match is not None:
            return match.study_area_id
    lowered = message.casefold()
    for area in areas:
        if area.study_area_id.casefold() in lowered:
            return area.study_area_id
        if area.administrative_region and area.administrative_region.casefold() in lowered:
            return area.study_area_id
    if session.study_area_id and any(a.study_area_id == session.study_area_id for a in areas):
        return session.study_area_id
    records = tuple(list_catalog())
    selected = select_default_study_area(
        areas,
        records,
        get_settings().preferred_real_pilot_study_area_id,
    )
    return selected.study_area_id if selected is not None else areas[0].study_area_id


def recognize_intent(message: str) -> AgentIntent:
    """Deterministic keyword-and-phrase intent classifier."""

    text = message.casefold()
    accessibility_terms = ("accessibility", "travel time", "travel-time", "coverage", "distance")
    if any(
        k in text
        for k in ("limitation", "reliable", "reliability", "trust", "caveat", "uncertain")
    ):
        return AgentIntent.LIMITATIONS_AND_RELIABILITY
    if any(k in text for k in ("weight", "scenario", "weighting", "sensitivity")):
        return AgentIntent.WEIGHT_SCENARIO
    if any(k in text for k in ("missing", "gap", "unavailable", "absent")) and not any(
        term in text for term in accessibility_terms
    ):
        return AgentIntent.DATA_GAPS
    if any(k in text for k in ("trend", "over time", "2000", "historical change")):
        return AgentIntent.TREND_ANALYSIS
    if any(
        k in text
        for k in (
            "plan",
            "planning",
            "mobile clinic",
            "candidate",
            "intervention",
            "resource",
        )
    ):
        return AgentIntent.RESOURCE_PLANNING
    if any(
        k in text
        for k in ("priority", "priorities", "prioritize", "investigate", "underserved")
    ):
        return AgentIntent.PRIORITY_ASSESSMENT
    if any(k in text for k in ("regional", "region", "parent region")):
        return AgentIntent.HEALTH_BURDEN_REGIONAL
    if any(k in text for k in ("national", "country", "territory")):
        return AgentIntent.HEALTH_BURDEN_COUNTRY
    if any(k in text for k in ("indicator", "available for", "what health indicators")):
        return AgentIntent.INDICATORS_LIST
    if any(term in text for term in accessibility_terms):
        return AgentIntent.ACCESSIBILITY_GAPS
    if any(
        k in text
        for k in ("burden", "disease", "condition", "reported")
    ):
        return AgentIntent.HEALTH_BURDEN_LOCAL
    return AgentIntent.PRIORITY_ASSESSMENT


def _extract_threshold(message: str, fallback: int) -> int:
    match = _THRESHOLD_RE.search(message)
    if match:
        return int(match.group(1))
    return fallback


def run_agent_turn(
    request: AgentChatRequest,
    principal: Principal,
) -> AgentChatResponse:
    """Execute one deterministic-first agent turn with optional LLM synthesis."""

    session = get_or_create_session(request.session_id, principal)
    study_area_id = _resolve_study_area_id(request.study_area_id, request.message, session)
    if study_area_id is not None and not can_access_study_area(principal, study_area_id):
        raise PermissionError("Study area access denied.")
    intent = recognize_intent(request.message)
    threshold = request.threshold_minutes or _extract_threshold(
        request.message,
        session.threshold_minutes,
    )
    geo_level = request.geographic_level or session.geographic_level

    session.study_area_id = study_area_id
    session.threshold_minutes = threshold
    session.geographic_level = geo_level
    session.last_intent = intent
    session.objective = request.message

    tool_calls: list[AgentToolCallRecord] = []
    evidence: list[AgentEvidenceItem] = []
    sources: set[str] = set()
    limitations: list[str] = []
    answer_parts: list[str] = []

    if study_area_id is None:
        return AgentChatResponse(
            session_id=session.session_id,
            study_area_id=None,
            geographic_level=geo_level,
            intent=intent,
            operating_mode=AgentOperatingMode.DETERMINISTIC,
            answer=(
                "No configured study area is available. "
                "Configure a study area in Data Explorer first."
            ),
            responded_at=datetime.now(UTC),
        )

    def _call(name: str, **kwargs: object) -> object:
        spec = AGENT_TOOL_REGISTRY[name]
        result = dispatch_agent_tool(name, principal=principal, **kwargs)
        tool_calls.append(
            AgentToolCallRecord(
                tool_name=name,
                arguments=dict(kwargs),
                read_only=spec.read_only,
                status="ok",
                summary=f"Executed {name}",
            )
        )
        return result

    if intent == AgentIntent.INDICATORS_LIST:
        ind_resp = cast(
            IndicatorListResponse,
            _call("list_available_health_indicators", study_area_id=study_area_id),
        )
        avail = [i for i in ind_resp.indicators if i.status.value == "available"]
        unavail = [i for i in ind_resp.indicators if i.status.value != "available"]
        area = get_study_area(study_area_id)
        territory = (
            area.administrative_region or area.country_name
            if area is not None
            else study_area_id
        )
        answer_parts.append(
            f"For {territory} ({study_area_id}, exact study-area scope), "
            f"{len(avail)} indicator(s) have "
            f"persisted observations and {len(unavail)} catalogued indicator(s) are unavailable "
            "at the selected study-area level."
        )
        for item in avail:
            evidence.append(
                AgentEvidenceItem(
                    title=item.indicator.name,
                    geographic_level=", ".join(item.indicator.supported_geography_levels),
                    classification=item.indicator.statistic_classification.value,
                    value_summary=f"{item.observation_count} observation(s)",
                    source_reference=item.indicator.source_dataset_id,
                )
            )
            sources.add(item.indicator.source_dataset_id)

    elif intent in (
        AgentIntent.HEALTH_BURDEN_LOCAL,
        AgentIntent.HEALTH_BURDEN_REGIONAL,
        AgentIntent.HEALTH_BURDEN_COUNTRY,
    ):
        ctx = cast(
            HealthBurdenContextResponse,
            _call("get_health_burden_observations_by_level", study_area_id=study_area_id),
        )
        if intent == AgentIntent.HEALTH_BURDEN_LOCAL:
            obs_list = ctx.study_area_observations
            scope_title = f"Study area ({ctx.study_area_region or study_area_id})"
        elif intent == AgentIntent.HEALTH_BURDEN_REGIONAL:
            obs_list = ctx.parent_region_observations
            scope_title = f"Parent region ({ctx.parent_region_name or 'N/A'})"
        else:
            obs_list = ctx.country_observations
            scope_title = f"Country context ({ctx.country_iso2})"

        if not obs_list:
            answer_parts.append(
                f"No persisted health-burden observations are available for {scope_title}. "
                "Absence of data is never treated as zero."
            )
        else:
            answer_parts.append(
                f"{scope_title} has {len(obs_list)} persisted observation(s). "
                "Values are strictly kept at their source geographic level."
            )
            for obs in obs_list[:6]:
                val_str = f"{obs.value:g} {obs.unit}" if obs.value is not None else obs.status.value
                evidence.append(
                    AgentEvidenceItem(
                        title=obs.indicator_id,
                        geographic_level=obs.geographic_unit.source_geography_level,
                        classification=obs.statistic_classification.value,
                        value_summary=f"{val_str} ({obs.period.label})",
                        source_reference=obs.source_table_reference or obs.source_dataset_id,
                        uncertainty_or_note=(
                            f"n={obs.sample_size}" if obs.sample_size else None
                        ),
                    )
                )
                sources.add(obs.source_dataset_id)
        limitations.extend(ctx.limitations)

    elif intent == AgentIntent.TREND_ANALYSIS:
        ctx = cast(
            HealthBurdenContextResponse,
            _call("get_health_burden_observations_by_level", study_area_id=study_area_id),
        )
        country_indicator = next(
            (
                indicator
                for indicator in list_indicators()
                if "COUNTRY" in indicator.supported_geography_levels
                and any(
                    obs.indicator_id == indicator.indicator_id
                    for obs in ctx.country_observations
                )
            ),
            None,
        )
        if country_indicator is None:
            trend: TemporalTrendResponse | None = None
        else:
            trend = cast(
                TemporalTrendResponse,
                _call(
                    "analyze_health_burden_trend",
                    country_iso2=ctx.country_iso2,
                    indicator_id=country_indicator.indicator_id,
                ),
            )
        if trend is not None and trend.status == ServiceAvailability.AVAILABLE and trend.points:
            answer_parts.append(
                f"Country-level {trend.indicator_name} ({ctx.country_iso2}) moved from "
                f"{trend.points[0].value:.1f} ({trend.start_period}) to "
                f"{trend.points[-1].value:.1f} ({trend.end_period}) {trend.unit} "
                f"({trend.percent_change:+.1f}%). This is a country-level result and "
                "is not a study-area estimate."
            )
            evidence.append(
                AgentEvidenceItem(
                    title=trend.indicator_name,
                    geographic_level="COUNTRY",
                    classification=trend.statistic_classification.value,
                    value_summary=(
                        f"{trend.points[0].value:.1f} -> {trend.points[-1].value:.1f} {trend.unit}"
                    ),
                    source_reference=(
                        trend.source_provenance[0].source_dataset_id
                        if trend.source_provenance
                        else "registered-country-source"
                    ),
                )
            )
            if trend.source_provenance:
                sources.update(
                    source.source_dataset_id for source in trend.source_provenance
                )
        else:
            answer_parts.append(
                trend.reason
                if trend is not None and trend.reason is not None
                else "No persisted country-level indicator is available for temporal analysis."
            )
            if trend is not None:
                limitations.extend(trend.limitations[:2])

    elif intent == AgentIntent.DATA_GAPS:
        ctx = cast(
            HealthBurdenContextResponse,
            _call("get_health_burden_observations_by_level", study_area_id=study_area_id),
        )
        priority = cast(
            HealthPriorityResult,
            _call(
                "assess_health_priority",
                study_area_id=study_area_id,
                threshold_minutes=threshold,
            ),
        )
        country_indicator = next(
            (
                indicator
                for indicator in list_indicators()
                if "COUNTRY" in indicator.supported_geography_levels
            ),
            None,
        )
        gap_report: HealthDataGapReport | None = None
        if country_indicator is not None:
            gap_report = cast(
                HealthDataGapReport,
                _call(
                    "report_health_data_gaps",
                    country_iso2=ctx.country_iso2,
                    indicator_id=country_indicator.indicator_id,
                    start_year=2020,
                    end_year=2025,
                ),
            )
        missing_str = ", ".join(priority.missing_dimensions) or "none"
        answer_parts.append(
            f"For {study_area_id}: missing priority dimensions = [{missing_str}]. "
            + (
                f"The registered country-level indicator has "
                f"{len(gap_report.gaps)} gap year(s) in 2020–2025."
                if gap_report is not None
                else "No registered country-level indicator is available for the gap check."
            )
        )
        limitations.extend(priority.limitations)

    elif intent == AgentIntent.WEIGHT_SCENARIO:
        sensitivity = cast(
            PrioritySensitivityResult,
            _call(
                "analyze_priority_sensitivity",
                study_area_id=study_area_id,
                threshold_minutes=threshold,
            ),
        )
        comp = cast(
            PriorityScenarioComparisonResult,
            _call(
            "compare_priority_scenarios",
            study_area_id=study_area_id,
            threshold_minutes=threshold,
            alternative_weights=PriorityWeights(
                health_burden=0.45,
                population_exposure=0.15,
                accessibility_gap=0.25,
                capacity_deficit=0.15,
            ),
            ),
        )
        base_score = comp.baseline_scenario.overall_score
        alt_score = comp.alternative_scenario.overall_score
        scenario_summary = ", ".join(
            f"{item.name}: "
            f"{item.overall_score:.1f}"
            if item.overall_score is not None
            else f"{item.name}: Unavailable"
            for item in sensitivity.scenarios
        )
        answer_parts.append(
            f"At {threshold} min for {study_area_id}: default weighting yields "
            f"{f'{base_score:.1f}' if base_score is not None else 'Unavailable'}, while "
            "burden-focused weights (0.45 burden / 0.25 access) yield "
            f"{f'{alt_score:.1f}' if alt_score is not None else 'Unavailable'}. "
            f"Preset sensitivity: {scenario_summary}. "
            "Missing dimensions remain unavailable in both scenarios."
        )
        limitations.extend(comp.notes)

    elif intent == AgentIntent.RESOURCE_PLANNING:
        sols = _call("list_persisted_optimization_solutions", study_area_id=study_area_id)
        count = sols.solution_count  # type: ignore[attr-defined]
        if count == 0:
            answer_parts.append(
                f"No persisted optimization solutions exist for {study_area_id}. "
                "Open /resource-planning to validate and run an explicit scenario."
            )
        else:
            first = sols.solutions[0]  # type: ignore[attr-defined]
            answer_parts.append(
                f"Found {count} persisted MCLP planning solution(s) for {study_area_id}. "
                f"Example {first.solution_id[:8]} "
                f"(p={first.p}, {first.threshold_seconds/60:g} min) "
                f"adds {first.newly_covered_population:,.0f} newly covered modeled population "
                f"relative to its baseline ({first.baseline_id[:8]}). These sites are "
                "hypothetical road-associated candidates, not verified clinics."
            )
            evidence.append(
                AgentEvidenceItem(
                    title=f"Persisted MCLP solution {first.solution_id[:8]}",
                    geographic_level="STUDY_AREA",
                    classification="hypothetical",
                    value_summary=(
                        f"+{first.newly_covered_population:,.0f} modeled pop. "
                        f"({first.selected_site_count} candidate site)"
                    ),
                    source_reference=f"optimization/solutions/{first.solution_id[:8]}",
                )
            )
        limitations.append(
            "Candidate locations are hypothetical and lack verified "
            "land access, staffing, or capacity."
        )

    else:
        # PRIORITY_ASSESSMENT, ACCESSIBILITY_GAPS, LIMITATIONS_AND_RELIABILITY
        ctx = cast(
            HealthBurdenContextResponse,
            _call("get_health_burden_observations_by_level", study_area_id=study_area_id),
        )
        limitations.extend(ctx.limitations)
        for source in ctx.source_provenance:
            limitations.extend(source.known_limitations)
        priority = cast(
            HealthPriorityResult,
            _call(
                "assess_health_priority",
                study_area_id=study_area_id,
                threshold_minutes=threshold,
            ),
        )
        combined = cast(
            CombinedBurdenAccessibilityResult,
            _call(
                "combine_health_burden_and_accessibility",
                study_area_id=study_area_id,
            ),
        )
        accessibility = combined.accessibility
        if accessibility.status == ServiceAvailability.AVAILABLE:
            matching_row = next(
                (
                    row
                    for row in accessibility.coverage
                    if row.get("threshold_min") == threshold
                ),
                None,
            )
            if matching_row is not None and accessibility.analysis_id:
                coverage_value = float(
                    cast(float, matching_row.get("coverage_percent", float("nan")))
                )
                covered_value = float(
                    cast(float, matching_row.get("covered_population", float("nan")))
                )
                outside_value = float(
                    cast(
                        float,
                        matching_row.get(
                            "population_outside_threshold",
                            float("nan"),
                        ),
                    )
                )
                answer_parts.append(
                    f"Current modeled accessibility context for {study_area_id}: "
                    f"{accessibility.analysis_id}, "
                    f"{accessibility.travel_mode or 'mode unavailable'}, "
                    f"{threshold} minutes, mapped facility categories "
                    f"{', '.join(accessibility.facility_categories) or 'unavailable'} "
                    f"({accessibility.selected_mapped_facility_count or 'unavailable'} included). "
                    f"Population dataset: {accessibility.population_dataset or 'unavailable'}; "
                    f"denominator {accessibility.total_valid_population:.2f} modeled people; "
                    f"coverage {coverage_value:.2f}% ({covered_value:.2f} modeled people within "
                    f"the threshold); population outside the modeled {threshold}-minute "
                    f"accessibility threshold {outside_value:.2f}. "
                    "This is modeled geographic accessibility, not confirmed service "
                    "availability or medical deprivation."
                )
                evidence.append(
                    AgentEvidenceItem(
                        title="Accessibility analytical context",
                        geographic_level="STUDY_AREA",
                        classification="modeled",
                        value_summary=(
                            f"{coverage_value:.2f}% within {threshold} min; "
                            f"{outside_value:.2f} modeled people outside the threshold"
                        ),
                        source_reference=(
                            f"accessibility-analysis.json · analysis {accessibility.analysis_id}"
                        ),
                        uncertainty_or_note=(
                            f"Facility categories: "
                            f"{', '.join(accessibility.facility_categories) or 'unavailable'}; "
                            f"fingerprint schema: "
                            f"{accessibility.fingerprint_schema or 'unavailable'}; "
                            f"result fingerprint: "
                            f"{accessibility.result_fingerprint_status or 'unavailable'}. "
                            "Modeled population is not a census count."
                        ),
                    )
                )
                sources.add("accessibility-analysis.json")
            elif intent == AgentIntent.ACCESSIBILITY_GAPS:
                answer_parts.append(
                    f"No persisted coverage row matches the requested {threshold}-minute "
                    "threshold, so no accessibility value is substituted."
                )
        elif intent == AgentIntent.ACCESSIBILITY_GAPS:
            answer_parts.append(
                "Current modeled accessibility evidence is unavailable or stale, so the "
                "assistant does not present an accessibility gap value."
            )

        score_str = (
            f"{priority.overall_score:.1f}/100 ({priority.status_label})"
            if priority.overall_score is not None
            else priority.status_label
        )
        missing_str = ", ".join(priority.missing_dimensions) or "none"
        if intent == AgentIntent.LIMITATIONS_AND_RELIABILITY:
            answer_parts.append(
                f"Assessment for {priority.geographic_entity} ({priority.geographic_level}) "
                f"is {priority.status_label}: missing dimension(s) = [{missing_str}]. "
                "Study-area, parent-region, and country observations remain strictly separated "
                "and are never downscaled or silently substituted."
            )
        else:
            answer_parts.append(
                f"For {priority.geographic_entity} ({priority.geographic_level}) "
                f"at {threshold} min, "
                f"the deterministic Health Priority score is {score_str}. "
                f"Missing dimension(s): {missing_str}."
            )
        for dim in priority.dimensions:
            val_desc = (
                f"{dim.normalized_score:.1f}/100 (raw: {dim.raw_value:,.1f} {dim.raw_unit or ''})"
                if dim.normalized_score is not None and dim.raw_value is not None
                else f"Unavailable ({dim.reason or dim.status.value})"
            )
            evidence.append(
                AgentEvidenceItem(
                    title=dim.label,
                    geographic_level=dim.geographic_level or priority.geographic_level,
                    classification=(
                        dim.statistic_classification.value
                        if dim.statistic_classification
                        else "unavailable"
                    ),
                    value_summary=val_desc,
                    source_reference=", ".join(dim.source_references) or "Not available",
                    uncertainty_or_note=dim.uncertainty_note or dim.reason,
                )
            )
            sources.update(dim.source_references)
        for obs in ctx.study_area_observations[:4]:
            sources.add(obs.source_table_reference or obs.source_dataset_id)
        limitations.extend(priority.limitations)

    deterministic_answer = " ".join(answer_parts)
    mode = AgentOperatingMode.DETERMINISTIC
    fallback_notice: str | None = None
    final_answer = deterministic_answer

    if llm_is_configured():
        evidence_json = json.dumps([item.model_dump() for item in evidence], ensure_ascii=False)
        llm_answer, fallback_reason = synthesize_with_optional_llm(
            user_question=request.message,
            deterministic_summary=deterministic_answer,
            evidence_json=evidence_json,
        )
        if llm_answer is not None:
            mode = AgentOperatingMode.LLM_ASSISTED
            final_answer = llm_answer
        else:
            fallback_notice = fallback_reason

    session.history.append({"role": "user", "content": request.message})
    session.history.append({"role": "assistant", "content": final_answer})
    if not save_agent_session(
        session.session_id,
        principal,
        session.model_dump(mode="json"),
    ):
        raise RuntimeError("Agent session could not be persisted.")

    return AgentChatResponse(
        session_id=session.session_id,
        study_area_id=study_area_id,
        geographic_level=geo_level,
        intent=intent,
        operating_mode=mode,
        fallback_notice=fallback_notice,
        answer=final_answer,
        tool_calls=tuple(tool_calls),
        evidence=tuple(evidence),
        source_references=tuple(sorted(sources)),
        limitations=tuple(dict.fromkeys(limitations)),
        responded_at=datetime.now(UTC),
    )
