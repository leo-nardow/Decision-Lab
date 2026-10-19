"""Utilitaires géographiques : CRS, emprise, déduplication."""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import box

CRS_COMPUTE = "EPSG:2154"
CRS_DISPLAY = "EPSG:4326"


def points_from_lonlat(df: pd.DataFrame, lon="lon", lat="lat") -> gpd.GeoDataFrame:
    """DataFrame WGS84 -> GeoDataFrame en Lambert-93 (lon/lat conservés)."""
    df = df.dropna(subset=[lon, lat]).copy()
    gdf = gpd.GeoDataFrame(
        df, geometry=gpd.points_from_xy(df[lon], df[lat]), crs=CRS_DISPLAY
    )
    return gdf.to_crs(CRS_COMPUTE)


def bbox_polygon_2154(bbox_wgs84: list[float]):
    """Emprise WGS84 -> polygone EPSG:2154."""
    poly = gpd.GeoSeries([box(*bbox_wgs84)], crs=CRS_DISPLAY).to_crs(CRS_COMPUTE)
    return poly.iloc[0]


def clip_to_bbox(gdf: gpd.GeoDataFrame, bbox_wgs84: list[float]) -> gpd.GeoDataFrame:
    poly = bbox_polygon_2154(bbox_wgs84)
    return gdf[gdf.intersects(poly)].copy()


def dedupe_close_points(
    gdf: gpd.GeoDataFrame, radius_m: float = 15.0, by: str = "type"
) -> gpd.GeoDataFrame:
    """Fusionne les points de même `by` distants de moins de `radius_m`.

    Approche par grille : on arrondit les coordonnées à `radius_m` puis on garde
    le premier point de chaque case. C'est volontairement simple (O(n)) ; deux
    points très proches mais de part et d'autre d'une frontière de case peuvent
    survivre tous les deux, ce qui est acceptable pour un décompte d'options.
    """
    if gdf.empty:
        return gdf
    key_x = np.floor(gdf.geometry.x / radius_m).astype("int64")
    key_y = np.floor(gdf.geometry.y / radius_m).astype("int64")
    keys = pd.DataFrame({"x": key_x.values, "y": key_y.values, "g": gdf[by].values}, index=gdf.index)
    keep = ~keys.duplicated(subset=["x", "y", "g"], keep="first")
    return gdf[keep.values].copy()
