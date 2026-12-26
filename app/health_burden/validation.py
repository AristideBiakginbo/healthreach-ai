"""Semantic checks for health observations and imported provider snapshots."""

from collections.abc import Sequence
from datetime import UTC, datetime

from app.health_burden.schemas import (
    HealthBurdenCatalog,
    HealthObservation,
    HealthObservationSnapshot,
    ObservationStatus,
    QualityAssessment,
    ValidationStatus,
)


def validate_observations(
    observations: Sequence[HealthObservation],
    catalog: HealthBurdenCatalog,
) -> None:
    """Reject duplicate rows and records that conflict with catalog definitions."""

    indicators = {item.indicator_id: item for item in catalog.indicators}
    sources = {item.source_dataset_id for item in catalog.sources}
    seen: set[str] = set()
    for observation in observations:
        if observation.observation_id in seen:
            raise ValueError(f"duplicate health observation: {observation.observation_id}")
        seen.add(observation.observation_id)
        indicator = indicators.get(observation.indicator_id)
        if indicator is None:
            raise ValueError(f"unknown health indicator: {observation.indicator_id}")
        if observation.condition_id != indicator.condition_id:
            raise ValueError("observation condition does not match its indicator")
        if observation.source_dataset_id != indicator.source_dataset_id:
            raise ValueError("observation source does not match its indicator")
        if observation.unit != indicator.unit:
            raise ValueError("observation unit does not match its indicator")
        if observation.numerator_semantics != indicator.numerator_semantics:
            raise ValueError("observation numerator does not match its indicator")
        if observation.denominator_semantics != indicator.denominator_semantics:
            raise ValueError("observation denominator does not match its indicator")
        if observation.statistic_classification != indicator.statistic_classification:
            raise ValueError("observation classification does not match its indicator")
        if (
            indicator.supported_geography_levels
            and observation.geographic_unit.source_geography_level
            not in indicator.supported_geography_levels
        ):
            raise ValueError("observation geography level is unsupported by its indicator")
        if observation.source_dataset_id not in sources:
            raise ValueError(f"unknown health source: {observation.source_dataset_id}")


def assess_snapshot(
    context_study_area_id: str,
    source_dataset_id: str,
    observations: Sequence[HealthObservation],
    catalog: HealthBurdenCatalog,
    assessed_at: datetime | None = None,
) -> QualityAssessment:
    """Validate a snapshot and summarize structural quality without implying coverage."""

    validate_observations(observations, catalog)
    counts = {
        status: sum(item.status == status for item in observations)
        for status in ObservationStatus
    }
    has_available_records = counts[ObservationStatus.AVAILABLE] > 0
    status = (
        ValidationStatus.VALID
        if has_available_records
        else ValidationStatus.INSUFFICIENT_DATA
    )
    return QualityAssessment(
        source_dataset_id=source_dataset_id,
        assessment_status=status,
        assessed_at=assessed_at or datetime.now(UTC),
        record_count=len(observations),
        available_record_count=counts[ObservationStatus.AVAILABLE],
        missing_record_count=counts[ObservationStatus.MISSING],
        suppressed_record_count=counts[ObservationStatus.SUPPRESSED],
        unavailable_record_count=counts[ObservationStatus.UNAVAILABLE],
        checks={
            "unique_observation_ids": True,
            "catalog_references_match": True,
            "indicator_units_match": True,
            "source_and_condition_match": True,
            "context_is_not_observation_geography": bool(context_study_area_id),
        },
        limitations=(
            "Structural validation does not establish source completeness, "
            "clinical validity, or geographic coverage.",
        ),
    )


def validate_snapshot(
    snapshot: HealthObservationSnapshot,
    catalog: HealthBurdenCatalog,
) -> None:
    if snapshot.quality_assessment.source_dataset_id != snapshot.source_dataset_id:
        raise ValueError("snapshot quality assessment references a different source")
    if snapshot.quality_assessment.record_count != len(snapshot.observations):
        raise ValueError("snapshot quality record count does not match its observations")
    if any(
        observation.source_dataset_id != snapshot.source_dataset_id
        for observation in snapshot.observations
    ):
        raise ValueError("snapshot contains observations from a different source")
    validate_observations(snapshot.observations, catalog)
