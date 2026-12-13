"""Local file ingestion and provider-independent dataset loading."""

from pathlib import Path
from typing import Literal

import geopandas as gpd

DatasetKind = Literal["facilities", "administrative", "other"]


def import_local_geodata(
    source_path: str | Path,
    destination_path: str | Path,
    dataset_kind: DatasetKind = "other",
) -> gpd.GeoDataFrame:
    """Import CSV or GeoJSON using a bounded local path and explicit CRS."""

    source = Path(source_path).resolve()
    destination = Path(destination_path).resolve()
    if source.suffix.lower() not in {".csv", ".geojson", ".json"}:
        raise ValueError("supported local imports are CSV and GeoJSON")
    destination.parent.mkdir(parents=True, exist_ok=True)

    if source.suffix.lower() == ".csv":
        import pandas as pd

        table = pd.read_csv(source)
        required = {"latitude", "longitude"}
        missing = required.difference(table.columns)
        if missing:
            raise ValueError(f"CSV missing required columns: {', '.join(sorted(missing))}")
        frame = gpd.GeoDataFrame(
            table,
            geometry=gpd.points_from_xy(table["longitude"], table["latitude"]),
            crs="EPSG:4326",
        )
    else:
        frame = gpd.read_file(source)
        if frame.crs is None:
            frame = frame.set_crs("EPSG:4326")
        elif frame.crs.to_epsg() != 4326:
            frame = frame.to_crs("EPSG:4326")

    driver = "GeoJSON" if destination.suffix.lower() == ".geojson" else "GPKG"
    frame.to_file(destination, driver=driver)
    if dataset_kind not in {"facilities", "administrative", "other"}:
        raise ValueError("unsupported dataset kind")
    return frame
