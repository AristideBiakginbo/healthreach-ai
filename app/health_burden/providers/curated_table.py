"""Controlled CSV/JSON ingestion adapter for verified curated health-burden tables."""

from __future__ import annotations

import csv
import json
import math
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.data_engineering.catalog import get_study_area
from app.health_burden.catalog import load_health_burden_catalog
from app.health_burden.ingestion import save_snapshot
from app.health_burden.schemas import (
    GeographicUnit,
    GeographyType,
    HealthObservation,
    HealthObservationSnapshot,
    ObservationStatus,
    ReportingPeriod,
    StatisticClassification,
    Stratum,
    UncertaintyInterval,
    ValidationStatus,
)
from app.health_burden.validation import assess_snapshot, validate_snapshot

REQUIRED_FIELDS = (
    "indicator_id",
    "geographic_unit_id",
    "geographic_name",
    "geography_type",
    "country_iso2",
    "country_iso3",
    "source_geography_code",
    "source_geography_code_system",
    "source_geography_level",
    "period_start",
    "period_end",
    "period_type",
    "period_label",
    "unit",
    "statistic_classification",
    "status",
    "source_table_reference",
)


class CuratedTableError(ValueError):
    """Raised when a curated health-burden table violates provenance or schema rules."""


def _clean_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _parse_float(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise CuratedTableError(f"{field_name} must be numeric, not boolean")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            parsed = float(stripped)
        except ValueError as error:
            raise CuratedTableError(f"{field_name} is not a valid number: {value}") from error
    elif isinstance(value, (int, float)):
        parsed = float(value)
    else:
        raise CuratedTableError(f"{field_name} must be numeric or null")
    if not math.isfinite(parsed):
        raise CuratedTableError(f"{field_name} must be finite")
    return parsed


def _parse_int(value: object, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise CuratedTableError(f"{field_name} must be an integer, not boolean")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return int(stripped)
        except ValueError as error:
            raise CuratedTableError(f"{field_name} is not a valid integer: {value}") from error
    if isinstance(value, int):
        return value
    raise CuratedTableError(f"{field_name} must be an integer or null")


def _parse_date(value: object, field_name: str) -> date:
    text = _clean_text(value)
    if text is None:
        raise CuratedTableError(f"{field_name} is required")
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise CuratedTableError(f"{field_name} must be ISO date YYYY-MM-DD: {text}") from error


def _parse_strata(value: object) -> tuple[Stratum, ...]:
    if value is None:
        return ()
    if isinstance(value, list):
        return tuple(Stratum.model_validate(item) for item in value)
    text = _clean_text(value)
    if text is None:
        return ()
    if text.startswith("["):
        decoded = json.loads(text)
        if not isinstance(decoded, list):
            raise CuratedTableError("strata JSON must be a list of objects")
        return tuple(Stratum.model_validate(item) for item in decoded)
    strata: list[Stratum] = []
    for part in text.split(";"):
        piece = part.strip()
        if not piece:
            continue
        if "=" not in piece:
            raise CuratedTableError(f"invalid stratum expression: {piece}")
        dim, label = piece.split("=", 1)
        strata.append(Stratum(dimension_name=dim.strip(), label=label.strip()))
    return tuple(strata)


def _parse_limitations(value: object, default_limitations: tuple[str, ...]) -> tuple[str, ...]:
    if value is None:
        return default_limitations
    if isinstance(value, list):
        items = tuple(str(item).strip() for item in value if str(item).strip())
        return items or default_limitations
    text = _clean_text(value)
    if text is None:
        return default_limitations
    items = tuple(part.strip() for part in text.split("|") if part.strip())
    return items or default_limitations


def _read_rows(input_path: Path) -> list[dict[str, Any]]:
    suffix = input_path.suffix.lower()
    if suffix == ".csv":
        with input_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise CuratedTableError("CSV file has no header row")
            missing = set(REQUIRED_FIELDS) - set(reader.fieldnames)
            if missing:
                raise CuratedTableError(
                    "CSV is missing required columns: " + ", ".join(sorted(missing))
                )
            return [dict(row) for row in reader]
    if suffix == ".json":
        payload = json.loads(input_path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            rows = payload.get("records")
        else:
            rows = payload
        if not isinstance(rows, list) or any(not isinstance(item, dict) for item in rows):
            raise CuratedTableError("JSON must be a list of objects or {'records': [...]}")
        return [dict(item) for item in rows]
    raise CuratedTableError("curated health tables must be .csv or .json files")


def parse_curated_health_records(
    rows: list[dict[str, Any]],
    source_dataset_id: str,
    extracted_at: datetime | None = None,
) -> tuple[HealthObservation, ...]:
    """Validate and convert curated CSV/JSON rows into HealthObservation objects."""

    if not rows:
        raise CuratedTableError("curated input contains no observation rows")
    catalog = load_health_burden_catalog()
    indicators = {item.indicator_id: item for item in catalog.indicators}
    sources = {item.source_dataset_id: item for item in catalog.sources}
    if source_dataset_id not in sources:
        raise CuratedTableError(f"unregistered source_dataset_id: {source_dataset_id}")

    extraction_time = extracted_at or datetime.now(UTC)
    if extraction_time.tzinfo is None:
        raise ValueError("extracted_at must include a timezone")

    observations: list[HealthObservation] = []
    seen_ids: set[str] = set()
    for index, row in enumerate(rows, start=1):
        missing = [field for field in REQUIRED_FIELDS if _clean_text(row.get(field)) is None]
        if missing:
            raise CuratedTableError(
                f"row {index} is missing required field(s): {', '.join(missing)}"
            )

        indicator_id = str(_clean_text(row["indicator_id"]))
        indicator = indicators.get(indicator_id)
        if indicator is None:
            raise CuratedTableError(f"row {index} references unknown indicator: {indicator_id}")
        if indicator.source_dataset_id != source_dataset_id:
            raise CuratedTableError(
                f"row {index} indicator {indicator_id} belongs to source "
                f"{indicator.source_dataset_id}, not {source_dataset_id}"
            )

        unit = str(_clean_text(row["unit"]))
        if unit != indicator.unit:
            raise CuratedTableError(
                f"row {index} unit '{unit}' does not match catalog unit '{indicator.unit}'"
            )

        raw_classification = str(_clean_text(row["statistic_classification"])).lower()
        try:
            classification = StatisticClassification(raw_classification)
        except ValueError as error:
            raise CuratedTableError(
                f"row {index} has invalid statistic_classification: {raw_classification}"
            ) from error
        if classification != indicator.statistic_classification:
            raise CuratedTableError(
                f"row {index} classification '{classification.value}' does not match "
                f"catalog classification '{indicator.statistic_classification.value}'"
            )

        raw_status = str(_clean_text(row["status"])).lower()
        try:
            status = ObservationStatus(raw_status)
        except ValueError as error:
            raise CuratedTableError(
                f"row {index} has invalid status: {raw_status}"
            ) from error

        value = _parse_float(row.get("value"), "value")
        if status == ObservationStatus.AVAILABLE and value is None:
            raise CuratedTableError(f"row {index} has status=available but value is missing")
        if status != ObservationStatus.AVAILABLE and value is not None:
            raise CuratedTableError(
                f"row {index} has status={status.value} and must not provide a numeric value"
            )

        try:
            geography = GeographicUnit(
                geographic_unit_id=str(_clean_text(row["geographic_unit_id"])),
                name=str(_clean_text(row["geographic_name"])),
                geography_type=GeographyType(str(_clean_text(row["geography_type"])).lower()),
                country_iso2=str(_clean_text(row["country_iso2"])),
                country_iso3=str(_clean_text(row["country_iso3"])),
                source_geography_code=str(_clean_text(row["source_geography_code"])),
                source_geography_code_system=str(
                    _clean_text(row["source_geography_code_system"])
                ),
                source_geography_level=str(_clean_text(row["source_geography_level"])),
                parent_geographic_unit_id=_clean_text(row.get("parent_geographic_unit_id")),
                boundary_reference=_clean_text(row.get("boundary_reference")),
                boundary_version=_clean_text(row.get("boundary_version")),
            )
            period = ReportingPeriod(
                start_date=_parse_date(row["period_start"], "period_start"),
                end_date=_parse_date(row["period_end"], "period_end"),
                period_type=str(_clean_text(row["period_type"])),
                label=str(_clean_text(row["period_label"])),
            )
        except (ValidationError, ValueError) as error:
            raise CuratedTableError(f"row {index} has invalid geography or period") from error

        if (
            indicator.supported_geography_levels
            and geography.source_geography_level not in indicator.supported_geography_levels
        ):
            raise CuratedTableError(
                f"row {index} geography level '{geography.source_geography_level}' is "
                f"unsupported by {indicator_id}"
            )

        strata = _parse_strata(row.get("strata"))
        uncertainty = None
        u_low = _parse_float(row.get("uncertainty_lower"), "uncertainty_lower")
        u_high = _parse_float(row.get("uncertainty_upper"), "uncertainty_upper")
        u_meaning = _clean_text(row.get("uncertainty_meaning"))
        if (u_low is None) != (u_high is None):
            raise CuratedTableError(
                f"row {index} uncertainty bounds must both be present or both empty"
            )
        if u_low is not None and u_high is not None:
            if u_meaning is None:
                raise CuratedTableError(
                    f"row {index} uncertainty_meaning is required when bounds are provided"
                )
            uncertainty = UncertaintyInterval(
                lower=u_low,
                upper=u_high,
                meaning=u_meaning,
                lower_percentile=_parse_float(
                    row.get("uncertainty_lower_percentile"),
                    "uncertainty_lower_percentile",
                ),
                upper_percentile=_parse_float(
                    row.get("uncertainty_upper_percentile"),
                    "uncertainty_upper_percentile",
                ),
            )

        strata_suffix = (
            ":".join(
                f"{item.dimension_name}={item.label or item.source_code or ''}"
                for item in strata
            )
            if strata
            else "all"
        )
        source_vintage = _clean_text(row.get("source_vintage"))
        observation_id = _clean_text(row.get("observation_id")) or (
            f"{indicator_id}:{geography.geographic_unit_id}:{period.label}:{strata_suffix}"
        )
        if observation_id in seen_ids:
            raise CuratedTableError(f"duplicate observation_id in input: {observation_id}")
        seen_ids.add(observation_id)

        try:
            observation = HealthObservation(
                observation_id=observation_id,
                indicator_id=indicator_id,
                condition_id=indicator.condition_id,
                geographic_unit=geography,
                period=period,
                strata=strata,
                value=value,
                unit=unit,
                numerator_semantics=indicator.numerator_semantics,
                denominator_semantics=indicator.denominator_semantics,
                statistic_classification=classification,
                source_dataset_id=source_dataset_id,
                source_record_id=_clean_text(row.get("source_record_id")),
                source_vintage=source_vintage,
                extracted_at=extraction_time,
                original_value=_clean_text(row.get("original_value"))
                or (str(value) if value is not None else None),
                source_table_reference=_clean_text(row["source_table_reference"]),
                denominator_reference=_clean_text(row.get("denominator_reference")),
                sample_size=_parse_int(row.get("sample_size"), "sample_size"),
                confidence_level=_parse_float(row.get("confidence_level"), "confidence_level"),
                uncertainty=uncertainty,
                status=status,
                validation_status=ValidationStatus.VALID,
                limitations=_parse_limitations(row.get("limitations"), indicator.limitations),
            )
        except ValidationError as error:
            raise CuratedTableError(f"row {index} violates HealthObservation schema") from error
        observations.append(observation)

    return tuple(observations)


def ingest_curated_health_table(
    context_study_area_id: str,
    source_dataset_id: str,
    input_path: str | Path,
    extracted_at: datetime | None = None,
) -> HealthObservationSnapshot:
    """Explicitly validate and persist a curated CSV/JSON health-burden table."""

    area = get_study_area(context_study_area_id)
    if area is None:
        raise ValueError("context_study_area_id is not a configured study area")
    path = Path(input_path)
    if not path.is_file():
        raise FileNotFoundError(f"curated health table not found: {path}")
    rows = _read_rows(path)
    extraction_time = extracted_at or datetime.now(UTC)
    observations = parse_curated_health_records(rows, source_dataset_id, extraction_time)
    if any(obs.geographic_unit.country_iso2 != area.iso_country_code for obs in observations):
        raise CuratedTableError(
            "curated observations must match the storage context study area's country"
        )
    catalog = load_health_burden_catalog()
    quality = assess_snapshot(
        context_study_area_id,
        source_dataset_id,
        observations,
        catalog,
        extraction_time,
    )
    snapshot = HealthObservationSnapshot(
        context_study_area_id=context_study_area_id,
        source_dataset_id=source_dataset_id,
        extracted_at=extraction_time,
        observations=observations,
        quality_assessment=quality,
    )
    validate_snapshot(snapshot, catalog)
    save_snapshot(snapshot)
    return snapshot
