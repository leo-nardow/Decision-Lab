"""Ingestion de la grille de population 200 m (INSEE Filosofi)."""
from __future__ import annotations

import logging
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd

from src.geo import CRS_COMPUTE, bbox_polygon_2154

log = logging.getLogger(__name__)

_GEO_EXT = (".gpkg", ".shp", ".geojson")


def find_local_file(local_dir: Path) -> Path | None:
    """Premier fichier géographique trouvé (zip dézippé si besoin)."""
    if not local_dir.exists():
        return None
    for z in local_dir.glob("*.zip"):
        target = local_dir / z.stem
        if not target.exists():
            with zipfile.ZipFile(z) as zf:
                zf.extractall(target)
    for ext in _GEO_EXT:
        found = sorted(local_dir.rglob(f"*{ext}"))
        if found:
            return found[0]
    return None


def _pick(columns, candidates: list[str]) -> str | None:
    lower = {c.lower(): c for c in columns}
    for cand in candidates:
        if cand.lower() in lower:
            return lower[cand.lower()]
    return None


def load_cells(path: Path, bbox_wgs84: list[float], pop_candidates: list[str], id_candidates: list[str]) -> gpd.GeoDataFrame:
    """Lit la grille, filtre sur l'emprise (lecture partielle), renvoie id/pop/geometry en EPSG:2154."""
    poly = bbox_polygon_2154(bbox_wgs84)
    # Lecture limitée à l'emprise : évite de charger toute la France
    try:
        crs = gpd.read_file(path, rows=1).crs
        bbox_native = gpd.GeoSeries([poly], crs=CRS_COMPUTE).to_crs(crs).total_bounds
        gdf = gpd.read_file(path, bbox=tuple(bbox_native))
    except Exception as e:  # lecteur sans support bbox
        log.warning("Lecture avec bbox impossible (%s), lecture complète", e)
        gdf = gpd.read_file(path)
    if gdf.crs is None:
        raise ValueError("Grille sans CRS : le définir dans le fichier source")
    gdf = gdf.to_crs(CRS_COMPUTE)

    pop_col = _pick(gdf.columns, pop_candidates)
    id_col = _pick(gdf.columns, id_candidates)
    if pop_col is None:
        raise ValueError(
            f"Colonne de population introuvable. Colonnes: {list(gdf.columns)}. "
            "Ajouter le bon nom dans filosofi.population_column_candidates."
        )
    gdf = gdf[gdf.intersects(poly)].copy()
    out = gpd.GeoDataFrame(
        {
            "id": gdf[id_col].astype(str) if id_col else gdf.index.astype(str),
            "pop": pd.to_numeric(gdf[pop_col], errors="coerce").fillna(0.0),
            "geometry": gdf.geometry,
        },
        crs=CRS_COMPUTE,
    )
    return out.drop_duplicates("id").reset_index(drop=True)
