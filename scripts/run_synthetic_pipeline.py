"""Execute the deterministic offline synthetic data pipeline."""

import json
import sys

from app.data_engineering.pipeline import run_synthetic_pipeline


def main() -> int:
    result = run_synthetic_pipeline()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
