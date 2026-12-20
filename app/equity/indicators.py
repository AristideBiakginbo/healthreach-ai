"""Pure calculations for the approved access-priority screening measure."""

import math
from collections.abc import Iterable

import numpy as np
from scipy.stats import rankdata

from app.equity.schemas import (
    ComponentPopulation,
    EquityCellInput,
    EquityStatus,
    PopulationComponent,
    RankComparison,
    ThresholdScreening,
)

DEFAULT_THRESHOLDS_MINUTES = (15, 30, 45, 60, 90, 120)
RECONCILIATION_TOLERANCE = 1e-6


def summarize_threshold(
    cells: Iterable[EquityCellInput],
    threshold_minutes: int,
) -> ThresholdScreening:
    """Partition all eligible positive population into exactly four outcomes."""

    if threshold_minutes <= 0:
        raise ValueError("threshold_minutes must be positive")

    populations = {component: 0.0 for component in PopulationComponent}
    eligible_population = 0.0
    seen_cell_ids: set[str] = set()
    for cell in cells:
        if cell.cell_id in seen_cell_ids:
            raise ValueError(f"duplicate cell identifier: {cell.cell_id}")
        seen_cell_ids.add(cell.cell_id)
        population = cell.population
        if not math.isfinite(population) or population < 0:
            raise ValueError(f"invalid population for cell {cell.cell_id}")
        if population == 0:
            continue

        status = cell.reachability_status
        if status == "reachable":
            if cell.travel_time_s is None:
                raise ValueError(f"reachable cell {cell.cell_id} has no travel time")
            component = (
                PopulationComponent.REACHABLE_WITHIN_THRESHOLD
                if cell.travel_time_s <= threshold_minutes * 60
                else PopulationComponent.REACHABLE_BEYOND_THRESHOLD
            )
        elif status == "unreachable":
            component = PopulationComponent.NETWORK_UNREACHABLE
        elif status == "unsnapped":
            component = PopulationComponent.UNSNAPPED
        else:
            raise ValueError(f"unsupported reachability status for cell {cell.cell_id}: {status}")
        populations[component] += population
        eligible_population += population

    component_total = sum(populations.values())
    reconciliation_error = abs(component_total - eligible_population)
    if reconciliation_error > RECONCILIATION_TOLERANCE:
        raise ArithmeticError("population components do not reconcile")

    if eligible_population == 0:
        status = EquityStatus.INSUFFICIENT_DATA
        coverage_percent = None
        priority_score = None
    else:
        status = EquityStatus.READY
        covered = populations[PopulationComponent.REACHABLE_WITHIN_THRESHOLD]
        coverage_percent = 100 * covered / eligible_population
        priority_score = 100 - coverage_percent

    components = {
        component: ComponentPopulation(
            population=population,
            percentage=(100 * population / eligible_population if eligible_population > 0 else 0.0),
        )
        for component, population in populations.items()
    }
    return ThresholdScreening(
        threshold_min=threshold_minutes,
        status=status,
        eligible_population=eligible_population,
        coverage_percent=coverage_percent,
        priority_score=priority_score,
        components=components,
        reconciliation_error=reconciliation_error,
    )


def summarize_sensitivity(
    cells: list[EquityCellInput],
    thresholds: tuple[int, ...] = DEFAULT_THRESHOLDS_MINUTES,
) -> list[ThresholdScreening]:
    """Evaluate the same cell results at each configured threshold."""

    if not thresholds or len(set(thresholds)) != len(thresholds):
        raise ValueError("thresholds must be nonempty and unique")
    return [summarize_threshold(cells, threshold) for threshold in thresholds]


def compare_unit_rankings(
    baseline_scores: dict[str, float],
    scenario_scores: dict[str, float],
    population_by_unit: dict[str, float],
    top_n: int,
) -> RankComparison:
    """Compare two complete unit rankings without inferring missing scores."""

    unit_ids = sorted(baseline_scores)
    if (
        len(unit_ids) < 2
        or set(unit_ids) != set(scenario_scores)
        or set(unit_ids) != set(population_by_unit)
        or top_n <= 0
        or top_n > len(unit_ids)
    ):
        return RankComparison(
            status=EquityStatus.INSUFFICIENT_DATA,
            comparable_unit_count=len(unit_ids),
            reason="Comparable scores and populations for at least two units are required.",
        )

    baseline_values = np.array([baseline_scores[key] for key in unit_ids])
    scenario_values = np.array([scenario_scores[key] for key in unit_ids])
    if (
        not np.isfinite(baseline_values).all()
        or not np.isfinite(scenario_values).all()
        or any(
            not math.isfinite(population_by_unit[key]) or population_by_unit[key] < 0
            for key in unit_ids
        )
    ):
        return RankComparison(
            status=EquityStatus.INVALID_INPUT,
            comparable_unit_count=len(unit_ids),
            reason="Scores must be finite and population values nonnegative.",
        )

    baseline_ranks = rankdata(-baseline_values, method="average")
    scenario_ranks = rankdata(-scenario_values, method="average")
    correlation: float | None = None
    if np.ptp(baseline_ranks) > 0 and np.ptp(scenario_ranks) > 0:
        correlation = float(np.corrcoef(baseline_ranks, scenario_ranks)[0, 1])

    baseline_top = set(sorted(unit_ids, key=lambda key: (-baseline_scores[key], key))[:top_n])
    scenario_top = set(sorted(unit_ids, key=lambda key: (-scenario_scores[key], key))[:top_n])
    overlap = 100 * len(baseline_top & scenario_top) / top_n
    baseline_exposure = sum(population_by_unit[key] for key in baseline_top)
    scenario_exposure = sum(population_by_unit[key] for key in scenario_top)
    return RankComparison(
        status=(EquityStatus.READY if correlation is not None else EquityStatus.INSUFFICIENT_DATA),
        comparable_unit_count=len(unit_ids),
        reason=(
            "Rank comparisons are descriptive and depend on the supplied units."
            if correlation is not None
            else "Rank correlation is undefined when either scenario has tied constant scores."
        ),
        spearman_rank_correlation=correlation,
        top_priority_overlap_percent=overlap,
        population_exposure_change=scenario_exposure - baseline_exposure,
        rank_changes={
            key: float(scenario_ranks[index] - baseline_ranks[index])
            for index, key in enumerate(unit_ids)
        },
    )
