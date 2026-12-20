"""Raster to population-demand-cell conversion."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from pyproj import Transformer
from shapely import transform as transform_geometry
from shapely.geometry import Polygon

from app.geospatial.schemas import PopulationDemandCell


def inspect_population_raster(raster_path: str | Path) -> dict[str, int | float | str | None]:
    """Report source raster states without interpreting nodata as population zero."""

    with rasterio.open(raster_path) as raster:
        values = raster.read(1)
        mask = raster.read_masks(1) > 0
        finite = np.isfinite(values)
        valid = mask & finite
        positive = valid & (values > 0)
        zero = valid & (values == 0)
        invalid = mask & (~finite | (values < 0))
        return {
            "crs": str(raster.crs) if raster.crs is not None else None,
            "width": raster.width,
            "height": raster.height,
            "source_pixel_count": int(values.size),
            "valid_positive_pixel_count": int(np.count_nonzero(positive)),
            "observed_zero_pixel_count": int(np.count_nonzero(zero)),
            "nodata_pixel_count": int(np.count_nonzero(~mask)),
            "invalid_pixel_count": int(np.count_nonzero(invalid)),
            "valid_population_total": float(values[positive].sum()),
            "nodata_value": (float(raster.nodata) if raster.nodata is not None else None),
        }


def raster_to_population_cells(
    raster_path: str | Path,
    study_area_id: str,
    boundary_path: str | Path,
    reference_year: int | None,
) -> tuple[list[PopulationDemandCell], float]:
    """Create positive population demand cells while preserving nodata semantics."""

    cells: list[PopulationDemandCell] = []
    excluded_population = 0.0
    with rasterio.open(raster_path) as raster:
        if raster.crs is None:
            raise ValueError("Population raster is missing CRS")
        boundary = gpd.read_file(boundary_path)
        if boundary.crs is None:
            raise ValueError("Study-area boundary is missing CRS")
        if boundary.empty:
            raise ValueError("Study-area boundary is empty")
        boundary_geometry = boundary.to_crs(raster.crs).geometry.union_all()
        if boundary_geometry.is_empty or not boundary_geometry.is_valid:
            raise ValueError("Study-area boundary geometry is invalid")
        raster_to_wgs84 = Transformer.from_crs(
            raster.crs,
            "EPSG:4326",
            always_xy=True,
        )
        values = raster.read(1)
        nodata = raster.nodata
        for row_index in range(raster.height):
            for column_index in range(raster.width):
                population = float(values[row_index, column_index])
                if nodata is not None and population == nodata:
                    continue
                if not np.isfinite(population) or population < 0:
                    continue
                if population == 0:
                    continue
                pixel_polygon = Polygon(
                    [
                        raster.transform @ (column_index, row_index),
                        raster.transform @ (column_index + 1, row_index),
                        raster.transform @ (column_index + 1, row_index + 1),
                        raster.transform @ (column_index, row_index + 1),
                    ]
                )
                clipped = pixel_polygon.intersection(boundary_geometry)
                if clipped.is_empty or clipped.area <= 0:
                    excluded_population += population
                    continue
                representative = transform_geometry(
                    clipped.representative_point(),
                    raster_to_wgs84.transform,
                    interleaved=False,
                )
                longitude, latitude = representative.coords[0]
                clipped_wgs84 = transform_geometry(
                    clipped,
                    raster_to_wgs84.transform,
                    interleaved=False,
                )
                cell_id = (
                    f"{study_area_id}-pop-{round(longitude, 7):.7f}"
                    f"-{round(latitude, 7):.7f}"
                )
                cells.append(
                    PopulationDemandCell(
                        cell_id=cell_id,
                        study_area_id=study_area_id,
                        population=population,
                        longitude=longitude,
                        latitude=latitude,
                        reference_year=reference_year,
                        geometry_wkt=clipped_wgs84.wkt,
                    )
                )
    total = sum(cell.population for cell in cells)
    if not np.isfinite(total):
        raise ValueError("Population cell total is non-finite")
    return cells, excluded_population
