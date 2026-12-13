"""Safe local storage for study-area-isolated data."""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "data"
SAFE_NAMESPACE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")


def validate_study_area_namespace(study_area_id: str) -> str:
    """Return a safe namespace or raise for unsafe or ambiguous IDs."""

    if not SAFE_NAMESPACE.fullmatch(study_area_id):
        raise ValueError("study_area_id contains unsupported path characters")
    return study_area_id


def study_area_directory(study_area_id: str) -> Path:
    """Return the dedicated on-disk directory for a study area."""

    namespace = validate_study_area_namespace(study_area_id)
    directory = DATA_ROOT / "processed" / namespace
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def metadata_directory() -> Path:
    """Return the local structured-metadata directory."""

    directory = DATA_ROOT / "metadata"
    directory.mkdir(parents=True, exist_ok=True)
    return directory
