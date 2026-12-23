"""Study-area accessibility configuration and cache-key tests."""

import sys
from pathlib import Path

import geopandas as gpd
import networkx as nx
import pytest
from shapely.geometry import Point, box

from app.domain.study_area import StudyArea
from app.geospatial import service
from app.geospatial.configuration import (
    available_facility_categories,
    effective_facility_categories,
    resolve_accessibility_configuration,
)
from app.geospatial.schemas import PopulationDemandCell
from scripts.run_accessibility import parse_args


def _area(
    study_area_id: str,
    *,
    thresholds: tuple[int, ...],
    crs: str,
    road_speeds: dict[str, float],
    facility_categories: tuple[str, ...],
) -> StudyArea:
    return StudyArea(
        study_area_id=study_area_id,
        country_name="Test country",
        iso_country_code="GB",
        travel_mode="driving",
        accessibility_thresholds_minutes=thresholds,
        projected_crs=crs,
        road_speed_profile_kmh=road_speeds,
        accessibility_facility_categories=facility_categories,
    )


def test_study_area_configuration_resolves_independent_settings() -> None:
    area_one = _area(
        "area-one",
        thresholds=(10, 20),
        crs="EPSG:32629",
        road_speeds={"primary": 25},
        facility_categories=("clinic",),
    )
    area_two = _area(
        "area-two",
        thresholds=(30, 60),
        crs="EPSG:32630",
        road_speeds={"primary": 50},
        facility_categories=("hospital",),
    )

    config_one = resolve_accessibility_configuration(area_one)
    config_two = resolve_accessibility_configuration(area_two)

    assert config_one.thresholds_minutes == (10, 20)
    assert config_one.metric_crs == "EPSG:32629"
    assert config_one.road_speed_profile["primary"] == 25
    assert config_one.facility_categories == ("clinic",)
    assert config_two.thresholds_minutes == (30, 60)
    assert config_two.metric_crs == "EPSG:32630"
    assert config_two.road_speed_profile["primary"] == 50
    assert config_two.facility_categories == ("hospital",)
    assert config_one.fingerprint != config_two.fingerprint


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"travel_mode": None}, "no configured travel mode"),
        ({"travel_mode": "walking"}, "Unsupported Accessibility travel mode"),
        ({"projected_crs": None}, "no configured projected CRS"),
        ({"projected_crs": "EPSG:4326"}, "projected CRS with metre units"),
    ],
)
def test_missing_or_unsupported_configuration_fails_explicitly(
    updates: dict[str, object],
    message: str,
) -> None:
    area = _area(
        "test-area",
        thresholds=(15, 30),
        crs="EPSG:32630",
        road_speeds={},
        facility_categories=(),
    ).model_copy(update=updates)

    with pytest.raises(ValueError, match=message):
        resolve_accessibility_configuration(area)


def test_legacy_defaults_are_explicit_and_fingerprinted() -> None:
    area = StudyArea(
        study_area_id="legacy-area",
        country_name="Test country",
        iso_country_code="GB",
        travel_mode="driving",
        projected_crs="EPSG:32630",
    )

    configuration = resolve_accessibility_configuration(area)

    assert configuration.thresholds_minutes == (15, 30, 45, 60, 90, 120)
    assert configuration.thresholds_source == "legacy_compatibility_default"
    assert configuration.road_speed_profile_source == "legacy_compatibility_profile"
    assert "accessibility_thresholds_minutes" in configuration.compatibility_defaults
    assert "road_speed_profile_kmh" in configuration.compatibility_defaults
    assert configuration.fingerprint


def test_cli_omitted_thresholds_use_area_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "argv", ["run_accessibility.py"])

    assert parse_args().thresholds is None


def test_available_facility_categories_are_read_from_isolated_dataset(
    tmp_path: Path,
) -> None:
    facilities = gpd.GeoDataFrame(
        {"facility_type": ["clinic", "hospital", "clinic"]},
        geometry=[Point(-3, 52), Point(-3.1, 52), Point(-3.2, 52)],
        crs="EPSG:4326",
    )
    facilities.to_file(tmp_path / "facilities.geojson", driver="GeoJSON")

    assert available_facility_categories(tmp_path) == ("clinic", "hospital")


def test_configured_facility_categories_must_exist_in_area_dataset() -> None:
    configuration = resolve_accessibility_configuration(
        _area(
            "area-with-configured-categories",
            thresholds=(15,),
            crs="EPSG:32630",
            road_speeds={},
            facility_categories=("hospital",),
        )
    )

    with pytest.raises(ValueError, match="not present in the selected dataset: hospital"):
        effective_facility_categories(configuration, ("clinic",))


def test_cache_key_changes_with_effective_area_configuration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = gpd.GeoDataFrame(
        geometry=[box(-6.01, 31.99, -5.98, 32.02)],
        crs="EPSG:4326",
    )
    boundary.to_file(tmp_path / "administrative.geojson", driver="GeoJSON")
    facilities = gpd.GeoDataFrame(
        {"source_id": ["facility-1"], "facility_type": ["clinic"]},
        geometry=[Point(-5.995, 32.005)],
        crs="EPSG:4326",
    )
    facilities.to_file(tmp_path / "facilities.geojson", driver="GeoJSON")
    (tmp_path / "population.tif").touch()

    population_cell = PopulationDemandCell(
        cell_id="cell-1",
        study_area_id="area-one",
        population=10,
        longitude=-5.995,
        latitude=32.005,
        geometry_wkt=Point(-5.995, 32.005).wkt,
    )

    def graph_with_primary_edge(*_args: object) -> nx.MultiDiGraph:
        graph = nx.MultiDiGraph()
        graph.graph["crs"] = "EPSG:4326"
        graph.graph["healthreach_source_crs"] = "EPSG:4326"
        graph.graph["healthreach_crs_provenance"] = "embedded_graphml"
        graph.add_node("a", x=-6.0, y=32.0)
        graph.add_node("b", x=-5.99, y=32.0)
        graph.add_edge("a", "b", length_m=100, road_type="primary")
        return graph

    monkeypatch.setattr(service, "load_graph", graph_with_primary_edge)
    monkeypatch.setattr(
        service,
        "raster_to_population_cells",
        lambda *_args: ([population_cell], 0.0),
    )
    monkeypatch.setattr(
        service,
        "inspect_population_raster",
        lambda *_args: {"source_record_count": 1},
    )
    original_apply_travel_times = service.apply_travel_times
    observed_times: list[float] = []

    def capture_travel_time(
        graph: nx.MultiDiGraph,
        profile: dict[str, float],
    ) -> nx.MultiDiGraph:
        weighted = original_apply_travel_times(graph, profile)
        observed_times.append(weighted["a"]["b"][0]["travel_time_s"])
        return weighted

    monkeypatch.setattr(service, "apply_travel_times", capture_travel_time)
    service._run_accessibility_cached.cache_clear()
    config_one = resolve_accessibility_configuration(
        _area(
            "area-one",
            thresholds=(15,),
            crs="EPSG:32629",
            road_speeds={"primary": 20},
            facility_categories=("clinic",),
        )
    )
    config_two = resolve_accessibility_configuration(
        _area(
            "area-one",
            thresholds=(30,),
            crs="EPSG:32630",
            road_speeds={"primary": 40},
            facility_categories=("clinic",),
        )
    )
    arguments = (
        "area-one",
        str(tmp_path),
        (),
        5000.0,
        5000.0,
        1.4,
        "same-source-fingerprint",
        None,
    )

    service._run_accessibility_cached(*arguments, config_one)
    service._run_accessibility_cached(*arguments, config_two)

    assert service._run_accessibility_cached.cache_info().misses == 2
    assert observed_times == pytest.approx([18.0, 9.0])
    service._run_accessibility_cached.cache_clear()
