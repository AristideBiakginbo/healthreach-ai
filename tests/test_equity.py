"""Equity screening calculations and persisted-data integration tests."""

import json
from pathlib import Path

import geopandas as gpd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from shapely.geometry import Point

from app.data_engineering import storage
from app.data_engineering.pipeline import run_synthetic_pipeline
from app.equity.indicators import (
    DEFAULT_THRESHOLDS_MINUTES,
    compare_unit_rankings,
    summarize_sensitivity,
    summarize_threshold,
)
from app.equity.schemas import (
    EquityCellInput,
    EquityStatus,
    PopulationComponent,
)
from app.equity.service import (
    get_equity_results,
    get_equity_sensitivity,
    get_equity_status,
    get_equity_summary,
)
from app.geospatial.service import (
    accessibility_outputs_are_current,
    run_accessibility,
)
from app.main import app


def _four_component_cells() -> list[EquityCellInput]:
    return [
        EquityCellInput(
            cell_id="within",
            population=10,
            reachability_status="reachable",
            travel_time_s=900,
        ),
        EquityCellInput(
            cell_id="beyond",
            population=20,
            reachability_status="reachable",
            travel_time_s=901,
        ),
        EquityCellInput(
            cell_id="unreachable",
            population=30,
            reachability_status="unreachable",
        ),
        EquityCellInput(
            cell_id="unsnapped",
            population=40,
            reachability_status="unsnapped",
        ),
    ]


def test_threshold_score_and_four_way_population_reconciliation() -> None:
    result = summarize_threshold(_four_component_cells(), 15)

    assert result.status == EquityStatus.READY
    assert result.eligible_population == 100
    assert result.coverage_percent == 10
    assert result.priority_score == 90
    assert result.reconciliation_error == 0
    assert result.components[PopulationComponent.REACHABLE_WITHIN_THRESHOLD].population == 10
    assert result.components[PopulationComponent.REACHABLE_BEYOND_THRESHOLD].population == 20
    assert result.components[PopulationComponent.NETWORK_UNREACHABLE].population == 30
    assert result.components[PopulationComponent.UNSNAPPED].population == 40
    assert sum(component.population for component in result.components.values()) == 100
    assert sum(component.percentage for component in result.components.values()) == 100


@pytest.mark.parametrize(
    "cells",
    [
        [],
        [
            EquityCellInput(
                cell_id="zero",
                population=0,
                reachability_status="reachable",
                travel_time_s=0,
            )
        ],
    ],
)
def test_empty_and_observed_zero_population_are_insufficient_not_missing(cells) -> None:
    result = summarize_threshold(cells, 30)

    assert result.status == EquityStatus.INSUFFICIENT_DATA
    assert result.eligible_population == 0
    assert result.coverage_percent is None
    assert result.priority_score is None
    assert all(component.population == 0 for component in result.components.values())


def test_invalid_population_is_rejected_not_silently_zeroed() -> None:
    with pytest.raises(ValidationError):
        EquityCellInput(
            cell_id="negative",
            population=-1,
            reachability_status="reachable",
            travel_time_s=10,
        )


def test_unknown_cell_state_and_reachable_missing_time_are_rejected() -> None:
    with pytest.raises(ValueError, match="unsupported reachability"):
        summarize_threshold(
            [
                EquityCellInput(
                    cell_id="invalid",
                    population=1,
                    reachability_status="invalid",
                )
            ],
            30,
        )
    with pytest.raises(ValueError, match="has no travel time"):
        summarize_threshold(
            [
                EquityCellInput(
                    cell_id="missing-time",
                    population=1,
                    reachability_status="reachable",
                )
            ],
            30,
        )


def test_duplicate_cell_identifiers_are_rejected() -> None:
    cell = EquityCellInput(
        cell_id="duplicate",
        population=1,
        reachability_status="unreachable",
    )

    with pytest.raises(ValueError, match="duplicate cell identifier"):
        summarize_threshold([cell, cell], 30)


def test_sensitivity_uses_exact_six_thresholds_deterministically() -> None:
    cells = _four_component_cells()
    first = summarize_sensitivity(cells)
    second = summarize_sensitivity(cells)

    assert tuple(item.threshold_min for item in first) == DEFAULT_THRESHOLDS_MINUTES
    assert [item.model_dump() for item in first] == [item.model_dump() for item in second]
    assert first[0].coverage_percent < first[1].coverage_percent
    assert all(
        first[index].coverage_percent <= first[index + 1].coverage_percent
        for index in range(len(first) - 1)
    )


def test_ranking_sensitivity_requires_comparable_units_and_reports_changes() -> None:
    insufficient = compare_unit_rankings(
        {"one": 40.0},
        {"one": 50.0},
        {"one": 100.0},
        top_n=1,
    )
    assert insufficient.status == EquityStatus.INSUFFICIENT_DATA
    assert insufficient.spearman_rank_correlation is None

    compared = compare_unit_rankings(
        {"a": 90.0, "b": 60.0, "c": 20.0},
        {"a": 40.0, "b": 80.0, "c": 50.0},
        {"a": 10.0, "b": 30.0, "c": 60.0},
        top_n=1,
    )
    assert compared.status == EquityStatus.READY
    assert compared.spearman_rank_correlation == -0.5
    assert compared.top_priority_overlap_percent == 0
    assert compared.population_exposure_change == 20
    assert compared.rank_changes["a"] == 2


def test_accessibility_persists_geo_parquet_and_equity_contracts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)
    run_synthetic_pipeline(study_area_id="synthetic-equity")
    directory = storage.study_area_directory("synthetic-equity")
    population_path = directory / "population.geojson"
    population_frame = gpd.read_file(population_path)
    outside_record = population_frame.iloc[0].to_dict()
    outside_record["cell_id"] = "outside-study-area"
    outside_record["population"] = 999
    outside_record["geometry"] = Point(200, 20)
    gpd.GeoDataFrame(
        [*population_frame.to_dict("records"), outside_record],
        geometry="geometry",
        crs=population_frame.crs,
    ).to_file(population_path, driver="GeoJSON")

    accessibility = run_accessibility(
        "synthetic-equity",
        str(directory),
        (15, 30, 45, 60, 90, 120),
    )

    cells_path = directory / "accessibility-cells.parquet"
    metadata_path = directory / "accessibility-analysis.json"
    assert cells_path.is_file()
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert metadata["spatial_unit_type"] == "population_raster_cell"
    assert metadata["dataset_checksums"]["roads.graphml"]
    assert metadata["analysis_id"] == accessibility["analysis_id"]
    assert metadata["population_quality"]["out_of_area_population"] == 999
    assert metadata["population_quality"]["processed_positive_demand_cell_count"] == 16

    status = get_equity_status("synthetic-equity")
    summary = get_equity_summary("synthetic-equity")
    sensitivity = get_equity_sensitivity("synthetic-equity")
    result_page = get_equity_results("synthetic-equity", 30, limit=3)

    assert status["status"] == "ready"
    assert summary["status"] == "ready"
    assert summary["unit_count"] == 16
    assert summary["eligible_population"] == 2045
    assert summary["administrative_comparison"]["status"] == "unavailable"
    threshold_15 = summary["thresholds"][0]
    assert threshold_15["threshold_min"] == 15
    assert sum(
        component["population"]
        for component in threshold_15["components"].values()
    ) == summary["eligible_population"]
    assert sensitivity["administrative_ranking"]["rank_correlation"] is None
    assert len(result_page["features"]) == 3
    assert result_page["features"][0]["properties"]["component"]
    assert accessibility_outputs_are_current(directory) is True

    with TestClient(app) as client:
        api_status = client.get(
            "/api/equity/status",
            params={"study_area_id": "synthetic-equity"},
        )
        api_summary = client.get(
            "/api/equity/summary",
            params={"study_area_id": "synthetic-equity"},
        )
        api_results = client.get(
            "/api/equity/results",
            params={
                "study_area_id": "synthetic-equity",
                "threshold_minutes": 30,
                "limit": 2,
            },
        )
        api_sensitivity = client.get(
            "/api/equity/sensitivity",
            params={"study_area_id": "synthetic-equity"},
        )

    assert api_status.json()["status"] == "ready"
    assert api_summary.json()["status"] == "ready"
    assert len(api_results.json()["features"]) == 2
    assert api_sensitivity.json()["status"] == "ready"
    facilities_path = directory / "facilities.geojson"
    facilities_path.write_text(
        facilities_path.read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )
    assert accessibility_outputs_are_current(directory) is False


def test_equity_status_rejects_invalid_persisted_geometry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)
    run_synthetic_pipeline(study_area_id="synthetic-invalid-geometry")
    directory = storage.study_area_directory("synthetic-invalid-geometry")
    run_accessibility(
        "synthetic-invalid-geometry",
        str(directory),
        (15, 30, 45, 60, 90, 120),
    )
    cells_path = directory / "accessibility-cells.parquet"
    frame = gpd.read_parquet(cells_path)
    frame.loc[frame.index[0], "geometry"] = None
    frame.to_parquet(cells_path, index=False)

    status = get_equity_status("synthetic-invalid-geometry")

    assert status["status"] == "insufficient_data"
    assert status["reason"] == "Some persisted demand-cell geometries are invalid."


def test_equity_status_distinguishes_invalid_and_unavailable_area(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)
    invalid = get_equity_status("../bad")
    unavailable = get_equity_status("not-configured")

    assert invalid["status"] == "invalid_input"
    assert unavailable["status"] == "unavailable"


def test_zero_population_within_all_cells_does_not_produce_score() -> None:
    result = summarize_threshold(
        [
            EquityCellInput(
                cell_id="zero",
                population=0,
                reachability_status="unreachable",
            )
        ],
        15,
    )

    assert result.priority_score is None
    assert result.status == EquityStatus.INSUFFICIENT_DATA


def test_equity_api_returns_explicit_unavailable_and_invalid_statuses() -> None:
    with TestClient(app) as client:
        unavailable = client.get(
            "/api/equity/summary",
            params={"study_area_id": "not-configured"},
        )
        invalid_area = client.get(
            "/api/equity/status",
            params={"study_area_id": "../bad"},
        )
        invalid_threshold = client.get(
            "/api/equity/results",
            params={
                "study_area_id": "not-configured",
                "threshold_minutes": "not-a-number",
            },
        )
        missing_parameters = [
            client.get(f"/api/equity/{endpoint}")
            for endpoint in ("status", "summary", "results", "sensitivity")
        ]

    assert unavailable.status_code == 200
    assert unavailable.json()["status"] == "unavailable"
    assert invalid_area.status_code == 422
    assert invalid_area.json()["status"] == "invalid_input"
    assert invalid_threshold.status_code == 422
    assert invalid_threshold.json()["status"] == "invalid_input"
    assert all(response.status_code == 422 for response in missing_parameters)
    assert all(response.json()["status"] == "invalid_input" for response in missing_parameters)
