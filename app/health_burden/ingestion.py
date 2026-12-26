"""Explicit, immutable persistence for validated health-burden source snapshots."""

import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pycountry

from app.data_engineering import storage
from app.data_engineering.catalog import get_study_area
from app.data_engineering.storage import validate_study_area_namespace
from app.health_burden.catalog import (
    WHO_TB_SOURCE_DATASET_ID,
    get_source,
    load_health_burden_catalog,
)
from app.health_burden.providers.who_gho import fetch_who_gho_tb_incidence
from app.health_burden.schemas import (
    GeographyType,
    HealthObservation,
    HealthObservationSnapshot,
)
from app.health_burden.validation import assess_snapshot, validate_snapshot

SAFE_SOURCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,159}$")


class HealthSnapshotIntegrityError(RuntimeError):
    """Raised when a persisted health snapshot cannot be safely interpreted."""


def _snapshot_directory(context_study_area_id: str) -> Path:
    safe_id = validate_study_area_namespace(context_study_area_id)
    return storage.DATA_ROOT / "processed" / safe_id / "health-burden"


def _sha256_text(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _checksum_path(snapshot_path: Path) -> Path:
    return snapshot_path.with_suffix(".json.sha256")


def snapshot_paths(
    context_study_area_id: str,
    source_dataset_id: str | None = None,
) -> tuple[Path, ...]:
    """List existing snapshots without creating or changing files."""

    directory = _snapshot_directory(context_study_area_id)
    if not directory.is_dir():
        return ()
    if source_dataset_id is not None:
        if not SAFE_SOURCE_ID.fullmatch(source_dataset_id):
            raise ValueError("source_dataset_id contains unsupported path characters")
        return tuple(sorted(directory.glob(f"{source_dataset_id}-*.json")))
    return tuple(sorted(directory.glob("*.json")))


def save_snapshot(snapshot: HealthObservationSnapshot) -> Path:
    """Persist one immutable snapshot under its context area's processed namespace."""

    if not SAFE_SOURCE_ID.fullmatch(snapshot.source_dataset_id):
        raise ValueError("source_dataset_id contains unsupported path characters")
    if get_source(snapshot.source_dataset_id) is None:
        raise ValueError(f"unregistered health source dataset: {snapshot.source_dataset_id}")
    if get_study_area(snapshot.context_study_area_id) is None:
        raise ValueError("snapshot context study area is not configured")

    validate_snapshot(snapshot, load_health_burden_catalog())
    directory = _snapshot_directory(snapshot.context_study_area_id)
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = snapshot.extracted_at.astimezone(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = directory / f"{snapshot.source_dataset_id}-{timestamp}.json"
    checksum_path = _checksum_path(path)
    if path.exists() or checksum_path.exists():
        raise FileExistsError("a snapshot with this extraction timestamp already exists")

    temporary_path = directory / f".{path.name}.{uuid4().hex}.part"
    temporary_checksum_path = directory / f".{checksum_path.name}.{uuid4().hex}.part"
    payload = snapshot.model_dump_json(indent=2)
    digest = _sha256_text(payload)
    try:
        with temporary_path.open("xb") as temporary_file:
            temporary_file.write(payload.encode("utf-8"))
        with temporary_checksum_path.open(
            "x", encoding="utf-8", newline="\n"
        ) as temp_checksum_file:
            temp_checksum_file.write(f"{digest}  {path.name}\n")
        temporary_path.replace(path)
        temporary_checksum_path.replace(checksum_path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        temporary_checksum_path.unlink(missing_ok=True)
        raise
    return path


def ingest_who_tb_incidence(
    context_study_area_id: str,
    country_iso3: str,
    timeout_seconds: float = 20,
    extracted_at: datetime | None = None,
    fetcher: Callable[[str, float, datetime | None], tuple[HealthObservation, ...]] | None = None,
) -> HealthObservationSnapshot:
    """Explicitly fetch, validate, and save WHO records for one country context.

    The context study area chooses the storage namespace only. Each observation
    retains the geography returned by WHO and is never assigned the context ID.
    """

    area = get_study_area(context_study_area_id)
    if area is None:
        raise ValueError("context_study_area_id is not a configured study area")
    code = country_iso3.strip().upper()
    country = pycountry.countries.get(alpha_3=code)
    if country is None:
        raise ValueError("country_iso3 must be an assigned ISO 3166-1 alpha-3 code")
    if country.alpha_2 != area.iso_country_code:
        raise ValueError("country_iso3 does not match the storage context study area's country")

    extraction_time = extracted_at or datetime.now(UTC)
    if extraction_time.tzinfo is None:
        raise ValueError("extracted_at must include a timezone")
    provider = fetcher or fetch_who_gho_tb_incidence
    observations = provider(code, timeout_seconds, extraction_time)
    if any(
        observation.geographic_unit.country_iso3 != code
        or observation.geographic_unit.source_geography_code != code
        or observation.geographic_unit.geography_type != GeographyType.COUNTRY
        or observation.geographic_unit.source_geography_level != "COUNTRY"
        for observation in observations
    ):
        raise ValueError("WHO provider returned an observation outside the requested country")
    catalog = load_health_burden_catalog()
    quality = assess_snapshot(
        context_study_area_id,
        WHO_TB_SOURCE_DATASET_ID,
        observations,
        catalog,
        extraction_time,
    )
    snapshot = HealthObservationSnapshot(
        context_study_area_id=context_study_area_id,
        source_dataset_id=WHO_TB_SOURCE_DATASET_ID,
        extracted_at=extraction_time,
        observations=observations,
        quality_assessment=quality,
    )
    validate_snapshot(snapshot, catalog)
    save_snapshot(snapshot)
    return snapshot


def load_snapshot(path: Path) -> HealthObservationSnapshot:
    """Read one persisted snapshot and verify checksum, catalog links, and contracts."""

    try:
        checksum_path = _checksum_path(path)
        if checksum_path.is_file():
            raw_checksum = checksum_path.read_text(encoding="utf-8").strip().split()
            if not raw_checksum or raw_checksum[0] != _sha256_file(path):
                raise HealthSnapshotIntegrityError(
                    "health observation snapshot failed SHA-256 checksum verification"
                )
        payload = json.loads(path.read_text(encoding="utf-8"))
        snapshot = HealthObservationSnapshot.model_validate(payload)
        if get_source(snapshot.source_dataset_id) is None:
            raise HealthSnapshotIntegrityError(
                f"unregistered health source dataset: {snapshot.source_dataset_id}"
            )
        if not path.name.startswith(f"{snapshot.source_dataset_id}-"):
            raise HealthSnapshotIntegrityError(
                "snapshot filename does not match its source_dataset_id"
            )
        validate_snapshot(snapshot, load_health_burden_catalog())
    except HealthSnapshotIntegrityError:
        raise
    except (OSError, ValueError) as error:
        raise HealthSnapshotIntegrityError(
            "health observation snapshot is unreadable or fails validation"
        ) from error
    return snapshot
