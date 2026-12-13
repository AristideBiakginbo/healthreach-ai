"""OpenStreetMap healthcare facility adapter."""

from pathlib import Path

import geopandas as gpd
import osmnx as ox
from shapely.geometry import Polygon


def fetch_osm_healthcare_facilities(
    study_area_id: str,
    boundary: Polygon,
    destination: str | Path,
) -> gpd.GeoDataFrame:
    """Fetch mapped healthcare facilities for a bounded polygon from OSMnx."""

    if boundary.is_empty or not boundary.is_valid:
        raise ValueError("boundary must be a valid nonempty polygon")
    tags: dict[str, bool | str | list[str]] = {
        "amenity": ["hospital", "clinic", "doctors", "health_post"],
        "healthcare": True,
    }
    frame = ox.features_from_polygon(boundary, tags)
    frame = frame.reset_index()
    frame = frame.to_crs("EPSG:4326")
    frame["study_area_id"] = study_area_id
    frame["source"] = "OpenStreetMap"
    output = Path(destination)
    output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_file(output, driver="GeoJSON")
    return frame
