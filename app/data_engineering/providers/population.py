"""WorldPop population adapter and local raster import guidance."""

from pathlib import Path

import rasterio
import requests
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry


def import_worldpop_geotiff(
    source_path: str | Path,
    destination_path: str | Path,
) -> dict[str, object]:
    """Import a local WorldPop GeoTIFF, preserve CRS/nodata, and copy it safely."""

    source = Path(source_path).resolve()
    destination = Path(destination_path).resolve()
    if not source.is_file():
        raise FileNotFoundError("WorldPop GeoTIFF does not exist")
    if source.suffix.lower() not in {".tif", ".tiff"}:
        raise ValueError("population source must be a GeoTIFF")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(source) as raster:
        if raster.crs is None:
            raise ValueError("population raster is missing a CRS")
        if raster.count != 1:
            raise ValueError("population raster must contain exactly one band")
        destination.write_bytes(source.read_bytes())
        return {
            "crs": raster.crs.to_string(),
            "bounds": tuple(raster.bounds),
            "width": raster.width,
            "height": raster.height,
            "nodata": raster.nodata,
            "dtype": raster.dtypes[0],
        }


def fetch_worldpop_raster(
    boundary: BaseGeometry,
    destination: str | Path,
    reference_year: int = 2025,
    resolution: str = "1km",
    timeout_seconds: float = 120,
) -> dict[str, object]:
    """Acquire a bounded WorldPop population-count raster from the v3 API."""

    if boundary.is_empty or not boundary.is_valid:
        raise ValueError("boundary must be valid")
    if reference_year < 2015 or reference_year > 2030:
        raise ValueError("WorldPop API supports 2015 through 2030")
    if resolution not in {"100m", "1km"}:
        raise ValueError("resolution must be 100m or 1km")

    body = {
        "geojson": mapping(boundary),
        "year": reference_year,
        "resolution": resolution,
        "layer": "population",
    }
    response = requests.post(
        "https://api.worldpop.org/v3/raster",
        json=body,
        headers={"Accept": "image/tiff, application/json"},
        timeout=timeout_seconds,
    )
    if response.status_code != 200:
        detail = response.text[:500]
        raise RuntimeError(
            f"WorldPop raster request failed: HTTP {response.status_code}: {detail}"
        )
    if "image/tiff" not in response.headers.get("Content-Type", "").lower():
        raise RuntimeError("WorldPop response was not a GeoTIFF")

    output = Path(destination)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".part")
    temporary.write_bytes(response.content)
    temporary.replace(output)
    with rasterio.open(output) as raster:
        if raster.crs is None:
            raise ValueError("population raster is missing CRS")
        if raster.crs.to_epsg() != 4326:
            raise ValueError("WorldPop population raster must use EPSG:4326")
        if raster.count != 1:
            raise ValueError("population raster must contain one band")
        return {
            "bytes": len(response.content),
            "crs": raster.crs.to_string(),
            "width": raster.width,
            "height": raster.height,
            "resolution": list(raster.res),
            "nodata": raster.nodata,
            "dtype": raster.dtypes[0],
            "total_population_header": response.headers.get("X-Total-Population"),
        }
