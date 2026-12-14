"""Raster to population-demand-cell conversion."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from shapely.geometry import box

from app.geospatial.schemas import PopulationDemandCell


def raster_to_population_cells(
    raster_path: str | Path,
    study_area_id: str,
    boundary_path: str | Path,
    reference_year: int,
) -> tuple[list[PopulationDemandCell], float]:
    """Create positive population demand cells while preserving nodata semantics."""

    boundary = gpd.read_file(boundary_path).to_crs("EPSG:4326")
    boundary_geometry = boundary.geometry.union_all()
    cells: list[PopulationDemandCell] = []
    excluded_population = 0.0
    with rasterio.open(raster_path) as raster:
        if raster.crs is None:
            raise ValueError("Population raster is missing CRS")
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
                longitude, latitude = raster.xy(row_index, column_index)
                pixel_polygon = box(
                    longitude - raster.res[0] / 2,
                    latitude - raster.res[1] / 2,
                    longitude + raster.res[0] / 2,
                    latitude + raster.res[1] / 2,
                )
                if not pixel_polygon.intersects(boundary_geometry):
                    excluded_population += population
                    continue
                representative = pixel_polygon.intersection(
                    boundary_geometry
                ).representative_point()
                cell_population = population
                if cell_population <= 0:
                    continue
                cell_id = (
                    f"{study_area_id}-pop-{round(representative.x, 7):.7f}"
                    f"-{round(representative.y, 7):.7f}"
                )
                clipped = pixel_polygon.intersection(boundary_geometry)
                cells.append(PopulationDemandCell(
                    cell_id=cell_id,
                    study_area_id=study_area_id,
                    population=cell_population,
                    longitude=representative.x,
                    latitude=representative.y,
                    reference_year=reference_year,
                    geometry_wkt=clipped.wkt,
                ))
    total = sum(cell.population for cell in cells)
    return cells, excluded_population + (0.0 if total >= 0 else 0.0)
