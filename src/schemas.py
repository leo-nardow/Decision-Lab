"""Schémas communs : contrat entre les rôles (voir docs/schemas.md)."""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

STOP_TYPES = [
    "bus", "tram_metro", "rail", "velo", "trottinette",
    "autopartage", "citiz", "autre",
]

STOPS_COLUMNS = ["id", "name", "type", "source", "network", "capacity", "lon", "lat", "geometry"]
CELLS_COLUMNS = ["id", "pop", "geometry"]
ACCESS_COLUMNS = ["cell_id", "n_total", "method"]


def validate_stops(gdf: gpd.GeoDataFrame) -> list[str]:
    """Retourne la liste des problèmes détectés (vide si OK)."""
    problems: list[str] = []
    missing = [c for c in STOPS_COLUMNS if c not in gdf.columns]
    if missing:
        problems.append(f"colonnes manquantes: {missing}")
        return problems
    if gdf["id"].duplicated().any():
        problems.append(f"{int(gdf['id'].duplicated().sum())} id dupliqués")
    bad_types = sorted(set(gdf["type"]) - set(STOP_TYPES))
    if bad_types:
        problems.append(f"types inconnus: {bad_types}")
    if (~gdf.geometry.is_valid).any():
        problems.append("géométries invalides")
    if gdf.geometry.isna().any():
        problems.append("géométries vides")
    if gdf.crs is None or gdf.crs.to_epsg() != 2154:
        problems.append("CRS différent de EPSG:2154")
    return problems


def validate_cells(gdf: gpd.GeoDataFrame) -> list[str]:
    problems: list[str] = []
    missing = [c for c in CELLS_COLUMNS if c not in gdf.columns]
    if missing:
        problems.append(f"colonnes manquantes: {missing}")
        return problems
    if gdf["id"].duplicated().any():
        problems.append("id de carreaux dupliqués")
    if (pd.to_numeric(gdf["pop"], errors="coerce") < 0).any():
        problems.append("population négative")
    if gdf.crs is None or gdf.crs.to_epsg() != 2154:
        problems.append("CRS différent de EPSG:2154")
    return problems
