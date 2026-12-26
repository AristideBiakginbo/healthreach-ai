"""Conservative geographic aggregation compatibility checks."""

from collections.abc import Sequence

from app.health_burden.schemas import GeographicUnit, HealthObservation


class IncompatibleAggregationError(ValueError):
    """Raised when source observations cannot support the requested geography."""


def aggregate_observations(
    observations: Sequence[HealthObservation],
    target_geography: GeographicUnit,
) -> HealthObservation:
    """Return an exact-geography observation; never infer or roll up health rates."""

    if len(observations) != 1:
        raise IncompatibleAggregationError(
            "Geographic aggregation requires a validated crosswalk and coverage "
            "assessment; no roll-up is available."
        )
    observation = observations[0]
    if observation.geographic_unit != target_geography:
        raise IncompatibleAggregationError(
            "The source geography does not exactly match the requested geography; "
            "national values cannot be downscaled to a local area."
        )
    return observation
