"""Execute and persist a study-area accessibility analysis."""

import argparse
import json
from pathlib import Path

from app.data_engineering.storage import study_area_directory
from app.geospatial.service import run_accessibility


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run modeled healthcare accessibility.",
    )
    parser.add_argument("--study-area-id", default="morocco-azilal")
    parser.add_argument(
        "--thresholds",
        default=None,
        help="Comma-separated thresholds; default uses study-area configuration.",
    )
    parser.add_argument("--max-population-snap-m", type=float, default=5000)
    parser.add_argument("--max-facility-snap-m", type=float, default=5000)
    parser.add_argument("--connector-speed-mps", type=float, default=1.4)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    thresholds = (
        None
        if args.thresholds is None
        else tuple(
            int(value.strip())
            for value in args.thresholds.split(",")
            if value.strip()
        )
    )
    directory = study_area_directory(args.study_area_id)
    summary = run_accessibility(
        args.study_area_id,
        str(directory),
        thresholds,
        (),
        args.max_population_snap_m,
        args.max_facility_snap_m,
        args.connector_speed_mps,
    )
    output = Path(directory) / "accessibility-summary.json"
    output.write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
