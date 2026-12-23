"""Baseline-aware orchestration for candidate and routing artifacts."""

from collections.abc import Collection
from functools import lru_cache

import networkx as nx

from app.data_engineering.storage import study_area_directory
from app.geospatial.network import (
    AuthoritativeGraphCRSDeclaration,
    apply_travel_times,
    load_graph,
    validate_metric_crs,
)
from app.geospatial.service import (
    authoritative_road_graph_crs,
    source_checksums,
)
from app.optimization.baseline import BaselineSnapshot, capture_baseline
from app.optimization.candidates import (
    CandidateGenerationResult,
    candidate_set_identity,
    generate_candidates,
)
from app.optimization.routing import (
    CandidateRoutingResult,
    route_candidate_set,
)
from app.optimization.schemas import CandidateGenerationParameters
from app.optimization.storage import (
    load_candidate_set,
    store_candidate_set,
    store_routing_result,
)


@lru_cache(maxsize=1)
def _load_weighted_graph_cached(
    path: str,
    graph_checksum: str,
    declared_crs: str | AuthoritativeGraphCRSDeclaration,
) -> nx.MultiDiGraph:
    graph = apply_travel_times(load_graph(path, declared_crs))
    graph.graph["healthreach_source_sha256"] = graph_checksum
    return graph


def _current_graph(baseline: BaselineSnapshot) -> nx.MultiDiGraph:
    directory = study_area_directory(baseline.contract.study_area_id)
    if source_checksums(directory) != baseline.contract.dataset_checksums:
        raise ValueError("Source datasets changed after baseline capture")
    graph_path = directory / "roads.graphml"
    graph_checksum = baseline.contract.dataset_checksums.get("roads.graphml")
    if graph_checksum is None:
        raise ValueError("Captured baseline has no road graph checksum")
    declared_crs: str | AuthoritativeGraphCRSDeclaration = (
        baseline.contract.source_road_crs
    )
    authoritative_declaration = authoritative_road_graph_crs(
        baseline.contract.study_area_id,
        graph_checksum,
    )
    if authoritative_declaration is not None:
        if authoritative_declaration.crs != baseline.contract.source_road_crs:
            raise ValueError("Baseline road CRS conflicts with validated catalog provenance")
        declared_crs = authoritative_declaration
    return _load_weighted_graph_cached(
        str(graph_path),
        graph_checksum,
        declared_crs,
    )


def generate_and_store_candidates(
    study_area_id: str,
    baseline_analysis_id: str,
    parameters: CandidateGenerationParameters,
) -> tuple[BaselineSnapshot, CandidateGenerationResult]:
    """Generate and persist a deterministic candidate set for an explicit baseline."""

    baseline = capture_baseline(study_area_id, baseline_analysis_id)
    if not validate_metric_crs(parameters.metric_crs).equals(
        validate_metric_crs(baseline.contract.metric_crs)
    ):
        raise ValueError("Candidate-generation metric CRS does not match the baseline")
    graph = _current_graph(baseline)
    result = generate_candidates(baseline, graph, parameters)
    store_candidate_set(baseline, result)
    return baseline, result


def route_and_store_candidates(
    baseline: BaselineSnapshot,
    candidate_set: CandidateGenerationResult,
    candidate_ids: Collection[str] | None = None,
) -> tuple[str, CandidateRoutingResult]:
    """Route and persist selected candidates with explicit completion states."""

    if candidate_set.candidates and any(
        item.source_baseline_analysis_id != baseline.contract.baseline_analysis_id
        for item in candidate_set.candidates
    ):
        raise ValueError("Candidate set does not match the selected baseline")
    if candidate_set.candidate_set_id != candidate_set_identity(
        baseline.contract.study_area_id,
        baseline.contract.baseline_analysis_id,
        baseline.contract.baseline_cells_sha256,
        baseline.contract.dataset_checksums,
        candidate_set.parameters,
    ):
        raise ValueError("Candidate set identity does not match the selected baseline")
    connector_speed = baseline.contract.analysis_parameters.get("connector_speed_mps")
    if not isinstance(connector_speed, (int, float)):
        raise ValueError("Baseline connector-speed assumption is unavailable")
    graph = _current_graph(baseline)
    result = route_candidate_set(
        graph=graph,
        candidate_set=candidate_set,
        connector_speed_mps=float(connector_speed),
        candidate_ids=candidate_ids,
    )
    artifact_directory = store_routing_result(
        baseline.contract,
        candidate_set,
        result,
    )
    return artifact_directory.name, result


def load_and_route_candidates(
    baseline: BaselineSnapshot,
    candidate_set_id: str,
    candidate_ids: Collection[str] | None = None,
) -> tuple[CandidateGenerationResult, str, CandidateRoutingResult]:
    """Reload a validated candidate set and route it against the captured baseline."""

    candidate_set = load_candidate_set(
        baseline.contract.study_area_id,
        candidate_set_id,
        baseline.contract,
    )
    routing_id, result = route_and_store_candidates(
        baseline,
        candidate_set,
        candidate_ids,
    )
    return candidate_set, routing_id, result
