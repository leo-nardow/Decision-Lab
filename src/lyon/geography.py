"""Official municipal geometry and explicit projected-coordinate handling."""

import hashlib
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests
from pyproj import CRS

from src.utils.storage import now, write_json

BOUNDARY_URL = "https://geo.api.gouv.fr/communes/69123?geometry=contour&format=geojson"
GRID_DOCUMENTATION = "https://inspire-mif.github.io/technical-guidelines/data/gg/dataspecification_gg.pdf"
METRIC_CRS = "EPSG:2154"
GRID_CRS = "EPSG:3035"


def download_boundary(path):
    """Explicit one-off acquisition; notebook execution never downloads data."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Source preservee, fichier deja present : {path}")
    response = requests.get(BOUNDARY_URL, timeout=60)
    response.raise_for_status()
    document = response.json()
    if document.get("properties", {}).get("code") != "69123":
        raise ValueError("La reponse ne correspond pas a Lyon 69123.")
    write_json(path, document)
    write_json(path.with_suffix(".source.json"), {
        "source": BOUNDARY_URL, "retrieved_at": now(),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "crs": "EPSG:4326", "geometry_vintage": "non fourni par API",
        "note": "API Geo officielle ; population API non utilisee sans millesime.",
    })
    return load_boundary(path)


def load_boundary(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Contour communal officiel absent : {path}. Fournir un GeoJSON "
            f"code=69123 ou appeler explicitement download_boundary. Source : {BOUNDARY_URL}"
        )
    frame = gpd.read_file(path)
    code_column = next((c for c in ("code", "INSEE_COM", "insee") if c in frame), None)
    if code_column is None:
        raise ValueError("Le contour doit identifier explicitement la commune (code=69123).")
    frame = frame.loc[frame[code_column].astype(str).eq("69123")].copy()
    if frame.empty or frame.crs is None:
        raise ValueError("Contour de Lyon absent ou projection inconnue.")
    if not frame.geom_type.isin(["Polygon", "MultiPolygon"]).all():
        raise ValueError("Le contour doit etre polygonal.")
    if frame.geometry.is_empty.any() or not frame.geometry.is_valid.all():
        raise ValueError("Geometrie communale vide ou invalide.")
    frame = frame.to_crs("EPSG:4326")
    geometry = frame.geometry.union_all()
    return gpd.GeoDataFrame({"code": ["69123"], "name": ["Lyon"]},
                            geometry=[geometry], crs="EPSG:4326")


def select_points(frame, boundary, latitude="latitude", longitude="longitude"):
    if frame.empty:
        return gpd.GeoDataFrame(frame.copy(), geometry=[], crs="EPSG:4326")
    lat = pd.to_numeric(frame[latitude], errors="raise")
    lon = pd.to_numeric(frame[longitude], errors="raise")
    if lat.isna().any() or lon.isna().any() or not (
        lat.between(-90, 90) & lon.between(-180, 180)
    ).all():
        raise ValueError("Coordonnees WGS84 absentes ou invalides ; verifier le CRS source.")
    points = gpd.GeoDataFrame(frame.copy(), geometry=gpd.points_from_xy(lon, lat),
                              crs="EPSG:4326")
    return points.loc[points.geometry.covered_by(boundary.geometry.iloc[0])].copy()


def area_km2(boundary):
    crs = CRS(METRIC_CRS)
    if not crs.is_projected:
        raise ValueError("Une projection metrique est requise.")
    return float(boundary.to_crs(crs).area.sum() / 1_000_000)
