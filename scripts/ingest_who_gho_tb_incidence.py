"""Explicit CLI ingestion for WHO GHO country-level TB incidence estimates."""

import argparse

from app.health_burden.ingestion import ingest_who_tb_incidence


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Fetch and persist WHO GHO country-level TB incidence rates. "
            "This command makes an external request; API reads and app startup do not."
        )
    )
    parser.add_argument("--context-study-area-id", required=True)
    parser.add_argument("--country-iso3", required=True)
    parser.add_argument("--timeout-seconds", type=float, default=20)
    arguments = parser.parse_args()

    snapshot = ingest_who_tb_incidence(
        context_study_area_id=arguments.context_study_area_id,
        country_iso3=arguments.country_iso3,
        timeout_seconds=arguments.timeout_seconds,
    )
    print(
        f"Saved {len(snapshot.observations)} source record(s); "
        f"quality={snapshot.quality_assessment.assessment_status.value}."
    )


if __name__ == "__main__":
    main()
