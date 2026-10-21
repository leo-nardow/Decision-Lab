"""INSPIRE 200 m squares; never allocate boundary population by area."""

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import box

from src.lyon.geography import GRID_CRS
from src.lyon.io import csv_chunks

GRID_PATTERN = r"^CRS3035RES(?P<size>\d+)mN(?P<north>\d+)E(?P<east>\d+)$"


def load_population(path, boundary, vintage=None, source=None, chunksize=50000):
    municipal = boundary.to_crs(GRID_CRS).geometry.iloc[0]
    xmin, ymin, xmax, ymax = municipal.bounds
    parts = []
    total = 0
    for chunk in csv_chunks(path, chunksize=chunksize):
        chunk.columns = chunk.columns.str.lower()
        if not {"idcar_200m", "ind"} <= set(chunk):
            raise ValueError(f"Schema INSEE non reconnu : {path}")
        coordinates = chunk["idcar_200m"].str.extract(GRID_PATTERN)
        if coordinates.isna().any().any():
            raise ValueError("Identifiant INSPIRE inconnu ; aucune position ne sera inventee.")
        coordinates = coordinates.astype("int64")
        if not coordinates["size"].eq(200).all():
            raise ValueError("Resolution differente de 200 m dans idcar_200m.")
        total += len(chunk)
        # INSPIRE identifiers encode the south-west corner in ETRS89 / LAEA.
        mask = (
            (coordinates.east <= xmax) & (coordinates.east + 200 >= xmin)
            & (coordinates.north <= ymax) & (coordinates.north + 200 >= ymin)
        )
        subset = chunk.loc[mask].copy()
        coords = coordinates.loc[mask]
        if subset.empty:
            continue
        geometry = box(coords.east.to_numpy(), coords.north.to_numpy(),
                       coords.east.to_numpy() + 200, coords.north.to_numpy() + 200)
        subset = gpd.GeoDataFrame(subset, geometry=geometry, crs=GRID_CRS)
        # Touching alone carries no municipal area.
        subset = subset.loc[subset.intersection(municipal).area > 0].copy()
        if not subset.empty:
            parts.append(subset)
    if not parts:
        raise ValueError("Aucun carreau intersectant Lyon dans la source.")
    cells = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=GRID_CRS)
    if cells.idcar_200m.duplicated().any():
        raise ValueError("Identifiants de carreaux dupliques ; choisir un seul millesime.")
    cells["population"] = pd.to_numeric(cells["ind"], errors="raise").astype(float)
    if not np.isfinite(cells.population).all() or cells.population.lt(0).any():
        raise ValueError("Population absente, negative ou non finie.")
    cells["area_m2"] = cells.area
    cells["density_km2"] = cells.population / (cells.area_m2 / 1_000_000)
    cells["boundary_class"] = np.where(cells.geometry.covered_by(municipal), "inclus", "frontalier")
    cells["area_in_lyon_m2"] = cells.intersection(municipal).area
    cells["vintage"] = str(vintage) if vintage is not None else "non confirme"
    cells["source"] = source or str(path)
    cells["density_scope"] = "carreau entier, pas la portion lyonnaise"
    cells["density_band"] = pd.cut(
        cells.density_km2, [-1, 2500, 10000, 20000, float("inf")],
        labels=["0-2 500", "2 500-10 000", "10 000-20 000", ">20 000"],
    ).astype(str)
    cells.attrs["national_rows"] = total
    cells.attrs["exterior_rows"] = total - len(cells)
    return cells


def attach_station_counts(cells, stations):
    result = cells.copy()
    for category in ("citiz", "gtfs", "gbfs"):
        points = stations.loc[stations["category"].eq(category)].to_crs(cells.crs).reset_index(drop=True)
        counts = pd.Series(dtype="int64")
        if not points.empty:
            matches = gpd.sjoin(
                points[["geometry"]], cells[["idcar_200m", "geometry"]],
                how="inner", predicate="intersects",
            )
            # A point on a grid edge is assigned once, to the lowest grid ID.
            matches = matches.sort_values("idcar_200m").loc[
                lambda table: ~table.index.duplicated(keep="first")
            ]
            counts = matches.groupby("idcar_200m").size()
        result[f"{category}_count"] = result.idcar_200m.map(counts).fillna(0).astype(int)
    return result


def assign_cells(cells, points):
    """Assign once, including edge points; uninhabited/unpublished squares stay null."""
    points = points.reset_index(drop=True).copy()
    matches = gpd.sjoin(points.to_crs(cells.crs)[["geometry"]],
                       cells[["idcar_200m", "geometry"]], how="left", predicate="intersects")
    matches = matches.sort_values("idcar_200m").loc[lambda table: ~table.index.duplicated()]
    points["cell_id"] = matches.idcar_200m.reindex(points.index)
    points["density_band"] = points.cell_id.map(cells.set_index("idcar_200m").density_band)
    return points
