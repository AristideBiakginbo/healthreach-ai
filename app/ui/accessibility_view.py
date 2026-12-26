"""Reusable, non-analytical accessibility context for presentation surfaces."""

from __future__ import annotations

from nicegui import ui

from app.geospatial.evidence import AccessibilityEvidence


def _people(value: float | None) -> str:
    return f"{value:,.2f} modeled people" if value is not None else "Unavailable"


def build_accessibility_context_rows(
    evidence: AccessibilityEvidence,
    threshold_minutes: int | None,
    *,
    coverage_percent: float | None = None,
    covered_population: float | None = None,
    population_outside_threshold: float | None = None,
) -> tuple[tuple[str, str], ...]:
    """Build the minimum analytical context that must accompany a result."""

    row = evidence.row_for(threshold_minutes)
    if row is not None:
        coverage_percent = (
            row.coverage_percent if coverage_percent is None else coverage_percent
        )
        covered_population = (
            row.covered_population if covered_population is None else covered_population
        )
        population_outside_threshold = (
            row.population_outside_threshold
            if population_outside_threshold is None
            else population_outside_threshold
        )
    threshold_label = (
        f"{threshold_minutes} minutes" if threshold_minutes is not None else "Unavailable"
    )
    outside_label = (
        f"Population outside the modeled {threshold_minutes}-minute accessibility threshold"
        if threshold_minutes is not None
        else "Population outside the modeled accessibility threshold"
    )
    if evidence.fingerprint_schema == "accessibility-result-v2":
        fingerprint_status = (
            "Result-affecting fingerprint v2 verified"
            if evidence.result_fingerprint_status == "verified"
            else "Result-affecting fingerprint v2 recorded; verification unavailable"
        )
    elif evidence.fingerprint_schema == "legacy-configuration-v1":
        fingerprint_status = (
            "Legacy configuration fingerprint v1 verified; run-specific result-affecting "
            "fingerprint unavailable"
        )
    elif evidence.fingerprint_schema == "legacy-v2-compatibility":
        fingerprint_status = (
            "Legacy compatibility check only; result-affecting fingerprint unavailable"
        )
    else:
        fingerprint_status = "Fingerprint verification unavailable"
    return (
        ("Study area", evidence.study_area_name),
        (
            "Facility categories",
            ", ".join(evidence.facility_categories) or "Unavailable",
        ),
        (
            "Included mapped facilities",
            (
                f"{evidence.included_facility_count:,}"
                if evidence.included_facility_count is not None
                else "Unavailable"
            ),
        ),
        ("Travel mode", evidence.travel_mode.title() if evidence.travel_mode else "Unavailable"),
        ("Accessibility threshold", threshold_label),
        ("Population dataset", evidence.population_dataset_label),
        ("Population denominator", _people(evidence.total_valid_population)),
        (
            "Modeled coverage",
            f"{coverage_percent:.2f}%" if coverage_percent is not None else "Unavailable",
        ),
        ("Population within modeled threshold", _people(covered_population)),
        (outside_label, _people(population_outside_threshold)),
        ("Analysis ID", evidence.analysis_id),
        ("Analysis timestamp", evidence.created_at or "Unavailable"),
        (
            "Connector speed",
            (
                f"{evidence.connector_speed_mps:g} m/s"
                if evidence.connector_speed_mps is not None
                else "Unavailable"
            ),
        ),
        ("Provenance fingerprint", fingerprint_status),
    )


def render_accessibility_context(
    evidence: AccessibilityEvidence,
    *,
    threshold_minutes: int | None = None,
    coverage_percent: float | None = None,
    covered_population: float | None = None,
    population_outside_threshold: float | None = None,
    coverage_note: str | None = None,
    heading: str = "Accessibility result context",
) -> None:
    """Render visible analytical context using existing HealthReach styles."""

    rows = build_accessibility_context_rows(
        evidence,
        threshold_minutes,
        coverage_percent=coverage_percent,
        covered_population=covered_population,
        population_outside_threshold=population_outside_threshold,
    )
    with ui.element("section").props(
        'aria-label="Accessibility analytical context"'
    ).classes("hmap-panel accessibility-evidence-panel"):
        ui.label(heading).classes("hmap-panel-heading")
        for label, value in rows:
            with ui.element("div").classes("hmap-prov-row"):
                ui.label(label).classes("hmap-prov-label")
                ui.label(value).classes("hmap-prov-value")
        if coverage_note:
            ui.label(coverage_note).classes("hmap-supporting-copy")
        ui.label(
            "Modeled geographic accessibility only. This is not evidence of actual "
            "healthcare service availability, facility capacity, clinical outcomes, "
            "or confirmed medical deprivation."
        ).classes("hmap-supporting-copy")
