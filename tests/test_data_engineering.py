"""Offline data engineering and study-area isolation tests."""

from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import geopandas as gpd
import networkx as nx
import pytest
from pydantic import ValidationError
from shapely.geometry import Point

from app.data_engineering import catalog, storage
from app.data_engineering.pipeline import run_synthetic_pipeline
from app.data_engineering.providers.boundaries import build_geoboundaries_url, fetch_geoboundaries
from app.data_engineering.providers.pbf import (
    normalize_facility_category,
    validate_pbf,
)
from app.data_engineering.providers.population import fetch_worldpop_raster
from app.data_engineering.validation import (
    duplicate_count,
    projected_crs_from_bounds,
    validate_coordinates,
    validate_population,
)
from app.domain.study_area import StudyArea


def test_synthetic_pipeline_is_reproducible_and_cataloged(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)

    first = run_synthetic_pipeline(
        seed=2026,
        study_area_id="synthetic-a",
    )
    second = run_synthetic_pipeline(
        seed=2026,
        study_area_id="synthetic-a",
    )

    assert first["dataset_count"] == 5
    assert second["dataset_count"] == 5
    assert first["population_total"] == 2045.0
    assert len(catalog.list_catalog("synthetic-a")) == 5
    assert (tmp_path / "processed" / "synthetic-a" / "roads.graphml").exists()
    assert (tmp_path / "processed" / "synthetic-a" / "quality.json").exists()


def test_study_area_catalog_isolated_by_namespace(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)
    run_synthetic_pipeline(study_area_id="synthetic-a")
    run_synthetic_pipeline(study_area_id="synthetic-b")

    assert len(catalog.list_catalog("synthetic-a")) == 5
    assert len(catalog.list_catalog("synthetic-b")) == 5
    assert all(
        record.study_area_id == "synthetic-a"
        for record in catalog.list_catalog("synthetic-a")
    )
    assert all(
        record.study_area_id == "synthetic-b"
        for record in catalog.list_catalog("synthetic-b")
    )


def test_duplicate_coordinate_population_and_crs_validation() -> None:
    frame = gpd.GeoDataFrame(
        {
            "facility_id": ["A", "A", "B"],
            "latitude": [1.0, 1.0, 95.0],
            "longitude": [2.0, 2.0, 3.0],
        },
        geometry=[
            Point(2.0, 1.0),
            Point(2.0, 1.0),
            Point(3.0, 95.0),
        ],
        crs="EPSG:4326",
    )

    coordinate_errors, geometry_errors = validate_coordinates(frame)
    assert duplicate_count(frame["facility_id"]) == 1
    assert coordinate_errors
    assert geometry_errors == []

    population = gpd.GeoDataFrame(
        {"population": [10.0, -1.0]},
        geometry=[Point(2.0, 1.0), Point(2.1, 1.1)],
        crs="EPSG:4326",
    )
    assert validate_population(population) == [1]
    assert projected_crs_from_bounds(-10, -5, 10, 5).startswith("EPSG:")


def test_unassigned_iso_country_code_is_rejected() -> None:
    with pytest.raises(ValidationError):
        StudyArea(
            study_area_id="invalid-code",
            country_name="Invalid",
            iso_country_code="ZZ",
        )


def test_geoboundaries_adapter_rejects_invalid_country_before_network() -> None:
    with pytest.raises(ValueError):
        fetch_geoboundaries("ZZ", 1, "unused.geojson")


def test_geoboundaries_url_uses_release_segment_and_iso3() -> None:
    assert build_geoboundaries_url("MA", 2) == (
        "https://www.geoboundaries.org/api/current/"
        "gbOpen/MAR/ADM2/"
    )


def test_worldpop_raster_rejects_invalid_resolution_before_network(
    tmp_path: Path,
) -> None:
    boundary = Point(-7.0, 31.5).buffer(0.01)
    with pytest.raises(ValueError):
        fetch_worldpop_raster(
            boundary,
            tmp_path / "population.tif",
            resolution="500m",
        )


def test_geoboundaries_http_404_is_reported_without_retry(
    tmp_path: Path,
) -> None:
    error = HTTPError(
        "https://www.geoboundaries.org/api/current/gbOpen/ZZZ/ADM2/",
        404,
        "Not Found",
        {},
        None,
    )
    with patch(
        "app.data_engineering.providers.boundaries.urlopen",
        side_effect=error,
    ):
        with pytest.raises(RuntimeError, match="HTTP 404"):
            fetch_geoboundaries("MA", 2, tmp_path / "boundary.geojson")


def test_local_pbf_validation_rejects_missing_and_invalid_files(
    tmp_path: Path,
) -> None:
    with pytest.raises(FileNotFoundError):
        validate_pbf(tmp_path / "missing.osm.pbf")
    invalid = tmp_path / "invalid.pbf"
    invalid.write_bytes(b"tiny")
    with pytest.raises(ValueError):
        validate_pbf(invalid)


def test_facility_category_normalization_is_conservative() -> None:
    assert normalize_facility_category({"healthcare": "hospital"}) == "hospital"
    assert normalize_facility_category({"amenity": "doctors"}) == "doctor"
    assert normalize_facility_category({"healthcare": "specialist"}) == "unknown"


def test_directed_graph_can_preserve_parallel_edges_and_round_trip(
    tmp_path: Path,
) -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge(
        "A",
        "B",
        key="primary",
        length_m=100.0,
        road_type="primary",
        speed_source="unknown",
    )
    graph.add_edge(
        "A",
        "B",
        key="service",
        length_m=80.0,
        road_type="service",
        speed_source="unknown",
    )
    graph.add_edge(
        "B",
        "C",
        key="primary",
        length_m=50.0,
        road_type="primary",
        speed_source="unknown",
    )
    path = tmp_path / "roads.graphml"
    nx.write_graphml(graph, path)
    reloaded = nx.read_graphml(path, node_type=str, force_multigraph=True)

    assert reloaded.is_directed()
    assert reloaded.number_of_edges() == 3
    assert reloaded.number_of_edges("A", "B") == 2
