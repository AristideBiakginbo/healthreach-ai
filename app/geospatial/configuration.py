"""Resolved, study-area-aware settings for modeled accessibility."""

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
from pyproj.exceptions import CRSError

from app.domain.study_area import StudyArea
from app.geospatial.network import ROAD_SPEEDS_KMH, validate_metric_crs

LEGACY_ACCESSIBILITY_THRESHOLDS_MINUTES = (15, 30, 45, 60, 90, 120)
LEGACY_DEFAULT_ROAD_SPEED_KMH = 35.0
ACCESSIBILITY_CONFIGURATION_VERSION = "study-area-accessibility-v1"
ACCESSIBILITY_CONFIGURATION_FINGERPRINT_VERSION = "study-area-accessibility-fingerprint-v2"
ACCESSIBILITY_ROUTING_METHOD = "reversed_directed_multi_source_dijkstra"
ACCESSIBILITY_POPULATION_DENOMINATOR_DEFINITION = (
    "sum_of_positive_eligible_modeled_population_in_study_area_"
    "including_unreachable_and_unsnapped"
)
SUPPORTED_ACCESSIBILITY_TRAVEL_MODES = ("driving",)


@dataclass(frozen=True)
class AccessibilityConfiguration:
    travel_mode: str
    thresholds_minutes: tuple[int, ...]
    thresholds_source: str
    metric_crs: str
    population_reference_year: int | None
    road_speed_profile_kmh: tuple[tuple[str, float], ...]
    road_speed_profile_source: str
    facility_categories: tuple[str, ...]
    facility_categories_source: str
    compatibility_defaults: tuple[str, ...]
    version: str = ACCESSIBILITY_CONFIGURATION_VERSION

    @property
    def road_speed_profile(self) -> dict[str, float]:
        return dict(self.road_speed_profile_kmh)

    def as_metadata(self) -> dict[str, object]:
        return {
            "configuration_version": self.version,
            "travel_mode": self.travel_mode,
            "accessibility_thresholds_minutes": list(self.thresholds_minutes),
            "thresholds_source": self.thresholds_source,
            "metric_crs": self.metric_crs,
            "population_reference_year": self.population_reference_year,
            "road_speed_profile_kmh": self.road_speed_profile,
            "road_speed_profile_source": self.road_speed_profile_source,
            "facility_categories": list(self.facility_categories),
            "facility_categories_source": self.facility_categories_source,
            "compatibility_defaults": list(self.compatibility_defaults),
        }

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(self.as_metadata(), sort_keys=True, allow_nan=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_result_affecting_fingerprint(
    *,
    study_area_id: str,
    configuration: AccessibilityConfiguration,
    dataset_fingerprint: str,
    effective_facility_categories: tuple[str, ...],
    thresholds_minutes: tuple[int, ...],
    maximum_population_snap_m: float,
    maximum_facility_snap_m: float,
    connector_speed_mps: float,
    algorithm_version: str = "healthreach-accessibility-v3",
    dataset_checksums: Mapping[str, str] | None = None,
    population_allocation_method: str = (
        "source_pixel_values_retained_without_fractional_area_weighting"
    ),
    routing_method: str = ACCESSIBILITY_ROUTING_METHOD,
    road_graph_source_crs: str | None = None,
    road_graph_crs_provenance: str | None = None,
    population_denominator_definition: str = ACCESSIBILITY_POPULATION_DENOMINATOR_DEFINITION,
) -> str:
    """Build a versioned deterministic fingerprint for one complete result configuration.

    This is intentionally separate from the legacy v1 configuration fingerprint:
    existing persisted artifacts remain readable while new runs and cache identities
    include every result-affecting input represented by the accessibility pipeline.
    """
    numeric_values = {
        "maximum_population_snap_m": maximum_population_snap_m,
        "maximum_facility_snap_m": maximum_facility_snap_m,
        "connector_speed_mps": connector_speed_mps,
    }
    canonical_numbers = {}
    for name, value in numeric_values.items():
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"{name} must be finite to build an accessibility fingerprint.")
        canonical_numbers[name] = number

    payload: dict[str, object] = {
        "fingerprint_version": ACCESSIBILITY_CONFIGURATION_FINGERPRINT_VERSION,
        "algorithm_version": algorithm_version,
        "study_area_id": study_area_id,
        "configuration": configuration.as_metadata(),
        "dataset_fingerprint": dataset_fingerprint,
        "effective_facility_categories": sorted(set(effective_facility_categories)),
        "thresholds_minutes": sorted(set(thresholds_minutes)),
        **canonical_numbers,
        "population_allocation_method": population_allocation_method,
        "population_denominator_definition": population_denominator_definition,
        "routing_method": routing_method,
        "road_graph_source_crs": road_graph_source_crs,
        "road_graph_crs_provenance": road_graph_crs_provenance,
    }
    if dataset_checksums is not None:
        payload["dataset_checksums"] = {
            name: checksum for name, checksum in sorted(dataset_checksums.items())
        }
    encoded = json.dumps(payload, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def resolve_accessibility_configuration(
    study_area: StudyArea,
) -> AccessibilityConfiguration:
    """Validate metadata and resolve explicitly identified legacy defaults."""

    travel_mode = (study_area.travel_mode or "").strip().casefold()
    if not travel_mode:
        raise ValueError(
            "Study area has no configured travel mode. Accessibility currently "
            "supports driving only; set travel_mode to 'driving'."
        )
    if travel_mode not in SUPPORTED_ACCESSIBILITY_TRAVEL_MODES:
        supported = ", ".join(SUPPORTED_ACCESSIBILITY_TRAVEL_MODES)
        raise ValueError(
            f"Unsupported Accessibility travel mode '{study_area.travel_mode}'. "
            f"Supported travel modes: {supported}."
        )

    if study_area.projected_crs is None:
        raise ValueError(
            "Study area has no configured projected CRS. Set projected_crs to a "
            "projected coordinate system with metre units."
        )
    try:
        metric_crs = validate_metric_crs(study_area.projected_crs).to_string()
    except (CRSError, TypeError, ValueError) as error:
        raise ValueError(
            "Study-area projected_crs must be a valid projected CRS with metre units."
        ) from error

    compatibility_defaults: list[str] = []
    thresholds = study_area.accessibility_thresholds_minutes
    if thresholds:
        thresholds_source = "study_area_metadata"
    else:
        thresholds = LEGACY_ACCESSIBILITY_THRESHOLDS_MINUTES
        thresholds_source = "legacy_compatibility_default"
        compatibility_defaults.append("accessibility_thresholds_minutes")

    speed_profile = {
        **ROAD_SPEEDS_KMH,
        "_default": LEGACY_DEFAULT_ROAD_SPEED_KMH,
        **{
            road_type: float(speed)
            for road_type, speed in study_area.road_speed_profile_kmh.items()
        },
    }
    if study_area.road_speed_profile_kmh:
        road_speed_profile_source = "study_area_overrides_with_legacy_fallbacks"
    else:
        road_speed_profile_source = "legacy_compatibility_profile"
        compatibility_defaults.append("road_speed_profile_kmh")
    compatibility_defaults.append("unlisted_road_category_speed_kmh")

    facility_categories = tuple(sorted(study_area.accessibility_facility_categories))
    facility_categories_source = (
        "study_area_metadata" if facility_categories else "all_mapped_dataset_categories"
    )
    return AccessibilityConfiguration(
        travel_mode="driving",
        thresholds_minutes=tuple(thresholds),
        thresholds_source=thresholds_source,
        metric_crs=metric_crs,
        population_reference_year=study_area.population_reference_year,
        road_speed_profile_kmh=tuple(sorted(speed_profile.items())),
        road_speed_profile_source=road_speed_profile_source,
        facility_categories=facility_categories,
        facility_categories_source=facility_categories_source,
        compatibility_defaults=tuple(compatibility_defaults),
    )


def available_facility_categories(directory: str | Path) -> tuple[str, ...]:
    """Read distinct, nonempty facility categories from a study area's local file."""

    path = Path(directory) / "facilities.geojson"
    if not path.is_file():
        raise ValueError(
            "Facility categories cannot be loaded because facilities.geojson is unavailable."
        )
    try:
        facilities = gpd.read_file(path)
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError(
            "Facility categories could not be read from this study area's dataset."
        ) from error
    if "facility_type" not in facilities.columns:
        raise ValueError(
            "The facility dataset is missing its required facility_type category field."
        )
    categories = {
        str(value).strip()
        for value in facilities["facility_type"].dropna().tolist()
        if str(value).strip()
    }
    if not categories:
        raise ValueError(
            "The facility dataset does not contain any classifiable facility categories."
        )
    return tuple(sorted(categories))


def effective_facility_categories(
    configuration: AccessibilityConfiguration,
    dataset_categories: tuple[str, ...],
) -> tuple[str, ...]:
    """Resolve configured categories against those actually present in the dataset."""

    available = set(dataset_categories)
    if not available:
        raise ValueError(
            "The facility dataset does not contain any classifiable facility categories."
        )
    configured = set(configuration.facility_categories)
    missing = configured - available
    if missing:
        categories = ", ".join(sorted(missing))
        raise ValueError(
            "Configured facility categories are not present in the selected dataset: "
            f"{categories}."
        )
    return tuple(sorted(configured or available))
