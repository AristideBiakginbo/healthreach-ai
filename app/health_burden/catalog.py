"""Health indicator catalog persistence and lookup helpers."""

import json
from pathlib import Path

from pydantic import TypeAdapter

from app.data_engineering.storage import DATA_ROOT
from app.health_burden.schemas import HealthBurdenCatalog, IndicatorDefinition, SourceDataset

WHO_TB_CONDITION_ID = "tuberculosis"
WHO_TB_SOURCE_DATASET_ID = "who-gho-tb-incidence-rate"
WHO_TB_INCIDENCE_INDICATOR_ID = "who-gho:MDG_0000000020"
WHO_TB_INCIDENCE_INDICATOR_CODE = "MDG_0000000020"

CATALOG_ADAPTER = TypeAdapter(HealthBurdenCatalog)


def health_burden_catalog_path() -> Path:
    """Return the health-specific catalog path without creating directories."""

    return DATA_ROOT / "metadata" / "health_burden_catalog.json"


def load_health_burden_catalog() -> HealthBurdenCatalog:
    """Load and validate persisted health indicator and source definitions."""

    path = health_burden_catalog_path()
    if not path.is_file():
        raise FileNotFoundError("health burden catalog is not configured")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError("health burden catalog is unreadable") from error
    return CATALOG_ADAPTER.validate_python(payload)


def list_indicators() -> tuple[IndicatorDefinition, ...]:
    return load_health_burden_catalog().indicators


def get_indicator(indicator_id: str) -> IndicatorDefinition | None:
    return next(
        (item for item in list_indicators() if item.indicator_id == indicator_id),
        None,
    )


def get_source(source_dataset_id: str) -> SourceDataset | None:
    catalog = load_health_burden_catalog()
    return next(
        (item for item in catalog.sources if item.source_dataset_id == source_dataset_id),
        None,
    )
