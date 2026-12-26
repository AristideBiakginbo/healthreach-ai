"""Explicit CLI ingestion for verified curated CSV/JSON health-burden tables."""

import argparse

from app.health_burden.providers.curated_table import ingest_curated_health_table


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Validate and persist a curated CSV or JSON health-burden table. "
            "Requires explicit operator invocation."
        )
    )
    parser.add_argument("--context-study-area-id", required=True)
    parser.add_argument("--source-dataset-id", required=True)
    parser.add_argument("--input-path", required=True)
    arguments = parser.parse_args()

    snapshot = ingest_curated_health_table(
        context_study_area_id=arguments.context_study_area_id,
        source_dataset_id=arguments.source_dataset_id,
        input_path=arguments.input_path,
    )
    print(
        f"Saved {len(snapshot.observations)} curated record(s) for "
        f"{snapshot.source_dataset_id}; "
        f"quality={snapshot.quality_assessment.assessment_status.value}."
    )


if __name__ == "__main__":
    main()
