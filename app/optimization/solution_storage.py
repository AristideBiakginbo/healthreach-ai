"""Immutable persistence for deterministic MCLP solution artifacts."""

import hashlib
import json
import os
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from pydantic import ValidationError

from app.data_engineering.storage import study_area_directory
from app.optimization.schemas import MCLPSolution
from app.optimization.solver import solution_identity

SOLUTION_FILE = "solution.json"
MANIFEST_FILE = "manifest.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _solution_directory(study_area_id: str) -> Path:
    return study_area_directory(study_area_id) / "optimization" / "solutions"


def _solution_identity(result: MCLPSolution) -> str:
    return solution_identity(
        result.baseline_id,
        result.candidate_set_id,
        result.routing_relation_id,
        result.p,
        result.threshold_seconds,
        result.input_checksums,
        result.scipy_version,
    )


def store_mclp_solution(study_area_id: str, result: MCLPSolution) -> Path:
    """Write a checksummed solution in a new directory without replacing artifacts."""

    if result.solution_id != _solution_identity(result):
        raise ValueError("MCLP solution ID does not match its provenance and parameters")
    root = _solution_directory(study_area_id)
    root.mkdir(parents=True, exist_ok=True)
    destination = root / result.solution_id
    if destination.exists():
        existing = load_mclp_solution(study_area_id, result.solution_id)
        if existing != result:
            raise ValueError("Existing MCLP solution conflicts with deterministic output")
        return destination

    temporary_directory = Path(tempfile.mkdtemp(prefix=f".{result.solution_id}-", dir=root))
    try:
        solution_path = temporary_directory / SOLUTION_FILE
        solution_path.write_text(
            result.model_dump_json(indent=2),
            encoding="utf-8",
        )
        manifest = {
            "artifact_type": "mclp_solution",
            "artifact_version": 1,
            "solution_id": result.solution_id,
            "baseline_id": result.baseline_id,
            "candidate_set_id": result.candidate_set_id,
            "routing_relation_id": result.routing_relation_id,
            "input_checksums": result.input_checksums,
            "file_checksums": {SOLUTION_FILE: _sha256(solution_path)},
            "created_at": datetime.now(UTC).isoformat(),
        }
        (temporary_directory / MANIFEST_FILE).write_text(
            json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False),
            encoding="utf-8",
        )
        os.replace(temporary_directory, destination)
    finally:
        if temporary_directory.exists():
            shutil.rmtree(temporary_directory)
    return destination


def load_mclp_solution(study_area_id: str, solution_id: str) -> MCLPSolution:
    """Load a solution only when its path, manifest, and content checksums reconcile."""

    if len(solution_id) != 24 or any(
        character not in "0123456789abcdef" for character in solution_id
    ):
        raise ValueError("solution_id has an invalid format")
    directory = _solution_directory(study_area_id) / solution_id
    manifest_path = directory / MANIFEST_FILE
    try:
        manifest_value = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError("MCLP solution manifest is unreadable") from error
    if not isinstance(manifest_value, dict):
        raise ValueError("MCLP solution manifest must be an object")
    manifest = cast(dict[str, object], manifest_value)
    if (
        manifest.get("artifact_type") != "mclp_solution"
        or manifest.get("artifact_version") != 1
        or manifest.get("solution_id") != solution_id
    ):
        raise ValueError("MCLP solution manifest identity is inconsistent")
    expected_checksums = manifest.get("file_checksums")
    if not isinstance(expected_checksums, dict) or set(expected_checksums) != {SOLUTION_FILE}:
        raise ValueError("MCLP solution manifest file checksums are invalid")
    actual_files = {
        path.name for path in directory.iterdir() if path.is_file() and path.name != MANIFEST_FILE
    }
    if actual_files != {SOLUTION_FILE}:
        raise ValueError("MCLP solution contains missing or unchecksummed files")
    solution_path = directory / SOLUTION_FILE
    if expected_checksums.get(SOLUTION_FILE) != _sha256(solution_path):
        raise ValueError("MCLP solution file checksum is invalid")
    try:
        result = MCLPSolution.model_validate_json(solution_path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError) as error:
        raise ValueError("MCLP solution result is invalid") from error
    if (
        result.solution_id != solution_id
        or result.solution_id != _solution_identity(result)
        or manifest.get("baseline_id") != result.baseline_id
        or manifest.get("candidate_set_id") != result.candidate_set_id
        or manifest.get("routing_relation_id") != result.routing_relation_id
        or manifest.get("input_checksums") != result.input_checksums
    ):
        raise ValueError("MCLP solution provenance does not reconcile")
    return result
