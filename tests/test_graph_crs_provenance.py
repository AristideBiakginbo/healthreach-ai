"""Graph CRS provenance and serialization tests using isolated GraphML fixtures."""

import hashlib
from pathlib import Path

import networkx as nx
import pytest
from pyproj import Transformer

from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.geospatial.network import (
    AuthoritativeGraphCRSDeclaration,
    load_graph,
)


def _write_graph(
    path: Path,
    crs: str | None,
    coordinates: tuple[float, float] = (-6.5, 32.1),
) -> None:
    graph = nx.MultiDiGraph()
    if crs is not None:
        graph.graph["crs"] = crs
    graph.add_node("A", x=coordinates[0], y=coordinates[1])
    graph.add_node("B", x=coordinates[0] + 0.01, y=coordinates[1])
    graph.add_edge("A", "B", length_m=100.0)
    nx.write_graphml(graph, path)


def _declaration(
    path: Path,
    crs: str,
    *,
    availability: DatasetStatus = DatasetStatus.VALIDATED,
    validation: ValidationStatus = ValidationStatus.VALIDATED,
) -> AuthoritativeGraphCRSDeclaration | None:
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    record = DatasetCatalogRecord(
        dataset_id="test-area-roads",
        study_area_id="test-area",
        dataset_name="OpenStreetMap road graph",
        source_organization="OpenStreetMap",
        source_url="https://www.openstreetmap.org/",
        file_checksum=f"sha256:{checksum}",
        data_format="GraphML",
        crs=crs,
        classification=DataClassification.REAL,
        availability_status=availability,
        validation_status=validation,
    )
    return AuthoritativeGraphCRSDeclaration.from_catalog_record(
        record,
        "test-area",
        checksum,
    )


def test_embedded_crs_survives_graphml_serialization_and_reload(
    tmp_path: Path,
) -> None:
    path = tmp_path / "embedded.graphml"
    _write_graph(path, "EPSG:4326")

    graph = load_graph(path)

    assert graph.graph["healthreach_source_crs"] == "EPSG:4326"
    assert graph.graph["healthreach_crs_provenance"] == "embedded_graphml"
    assert graph.graph["crs"] == "EPSG:4326"
    assert graph.nodes["A"]["x"] == pytest.approx(-6.5)
    assert graph.nodes["A"]["y"] == pytest.approx(32.1)


def test_missing_embedded_crs_uses_checksum_matched_validated_catalog_declaration(
    tmp_path: Path,
) -> None:
    path = tmp_path / "catalog-declared.graphml"
    _write_graph(path, None)
    declaration = _declaration(path, "EPSG:4326")

    assert declaration is not None
    graph = load_graph(path, declaration)

    assert graph.graph["healthreach_source_crs"] == "EPSG:4326"
    assert graph.graph["healthreach_crs_provenance"] == declaration.provenance
    assert graph.nodes["A"]["x"] == pytest.approx(-6.5)
    assert graph.nodes["A"]["y"] == pytest.approx(32.1)


def test_catalog_crs_conflicting_with_embedded_crs_is_rejected(
    tmp_path: Path,
) -> None:
    path = tmp_path / "conflicting.graphml"
    _write_graph(path, "EPSG:4326")
    declaration = _declaration(path, "EPSG:32629")

    assert declaration is not None
    with pytest.raises(ValueError, match="conflicts"):
        load_graph(path, declaration)


def test_missing_crs_without_validated_matching_provenance_is_rejected(
    tmp_path: Path,
) -> None:
    path = tmp_path / "unproven.graphml"
    _write_graph(path, None)
    unvalidated = _declaration(
        path,
        "EPSG:4326",
        availability=DatasetStatus.DOWNLOADED,
        validation=ValidationStatus.NOT_ASSESSED,
    )

    assert unvalidated is None
    with pytest.raises(ValueError, match="missing required embedded CRS"):
        load_graph(path)
    with pytest.raises(ValueError, match="missing required embedded CRS"):
        load_graph(path, "EPSG:4326")


def test_projected_embedded_crs_is_normalized_to_wgs84(
    tmp_path: Path,
) -> None:
    coordinates = Transformer.from_crs(
        "EPSG:4326",
        "EPSG:32629",
        always_xy=True,
    ).transform(-6.5, 32.1)
    path = tmp_path / "projected.graphml"
    _write_graph(path, "EPSG:32629", coordinates)

    graph = load_graph(path)

    assert graph.graph["healthreach_source_crs"] == "EPSG:32629"
    assert graph.graph["crs"] == "EPSG:4326"
    assert graph.nodes["A"]["x"] == pytest.approx(-6.5, abs=1e-8)
    assert graph.nodes["A"]["y"] == pytest.approx(32.1, abs=1e-8)
