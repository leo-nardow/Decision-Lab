"""Ingestion GTFS : arrêts typés d'après les lignes qui les desservent."""
from __future__ import annotations

import io
import logging
import zipfile
from pathlib import Path

import pandas as pd

from src.geo import points_from_lonlat

log = logging.getLogger(__name__)

# Priorité : le type le plus « lourd » l'emporte pour un arrêt multimodal.
_PRIORITY = {"tram_metro": 3, "rail": 2, "bus": 1, "autre": 0}


def route_type_to_class(route_type) -> str:
    """GTFS route_type (standard + codes étendus HVT) -> classe interne."""
    try:
        rt = int(route_type)
    except (TypeError, ValueError):
        return "autre"
    if rt in (0, 1, 5, 7, 12) or 900 <= rt < 1000 or 400 <= rt < 500:
        return "tram_metro"   # tram, métro, câble, funiculaire, monorail, urbain ferré
    if rt == 2 or 100 <= rt < 200:
        return "rail"
    if rt in (3, 11) or 200 <= rt < 300 or 700 <= rt < 800 or 800 <= rt < 900:
        return "bus"          # bus, trolleybus, car, bus urbain
    return "autre"


def _read_csv(zf: zipfile.ZipFile, name: str, usecols: list[str] | None = None) -> pd.DataFrame | None:
    candidates = [n for n in zf.namelist() if n.split("/")[-1] == name]
    if not candidates:
        return None
    with zf.open(candidates[0]) as f:
        raw = f.read()
    try:
        return pd.read_csv(
            io.BytesIO(raw), dtype=str, encoding="utf-8-sig",
            usecols=(lambda c: c.strip() in usecols) if usecols else None,
        )
    except ValueError:
        return None


def stops_from_gtfs_zip(zip_path: Path, network: str) -> pd.DataFrame:
    """Lit un GTFS (.zip) et renvoie un DataFrame d'arrêts typés (WGS84)."""
    with zipfile.ZipFile(zip_path) as zf:
        stops = _read_csv(zf, "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon", "location_type", "parent_station"])
        if stops is None:
            raise ValueError(f"{zip_path.name}: stops.txt introuvable")
        stops.columns = [c.strip() for c in stops.columns]
        if "location_type" in stops.columns:
            stops = stops[stops["location_type"].fillna("0").isin(["0", ""])]
        stops["lat"] = pd.to_numeric(stops["stop_lat"], errors="coerce")
        stops["lon"] = pd.to_numeric(stops["stop_lon"], errors="coerce")
        stops = stops.dropna(subset=["lat", "lon"])
        stops = stops[(stops.lat != 0) & (stops.lon != 0)]

        types = _stop_types(zf)
        stops["type"] = stops["stop_id"].map(types).fillna("bus")

    out = pd.DataFrame({
        "id": "gtfs:" + _slug(network) + ":" + stops["stop_id"].astype(str),
        "name": stops.get("stop_name"),
        "type": stops["type"],
        "source": "gtfs",
        "network": network,
        "capacity": float("nan"),
        "lon": stops["lon"],
        "lat": stops["lat"],
    })
    return out.drop_duplicates("id").reset_index(drop=True)


def _stop_types(zf: zipfile.ZipFile) -> dict[str, str]:
    """stop_id -> type, via stop_times -> trips -> routes. Repli : {} (tout en bus)."""
    routes = _read_csv(zf, "routes.txt", ["route_id", "route_type"])
    trips = _read_csv(zf, "trips.txt", ["trip_id", "route_id"])
    st = _read_csv(zf, "stop_times.txt", ["trip_id", "stop_id"])
    if routes is None or trips is None or st is None:
        log.warning("GTFS sans routes/trips/stop_times : arrêts typés 'bus' par défaut")
        return {}
    routes.columns = [c.strip() for c in routes.columns]
    trips.columns = [c.strip() for c in trips.columns]
    st.columns = [c.strip() for c in st.columns]
    routes["cls"] = routes["route_type"].map(route_type_to_class)
    route_cls = routes.set_index("route_id")["cls"]
    trips["cls"] = trips["route_id"].map(route_cls)
    trip_cls = trips.drop_duplicates("trip_id").set_index("trip_id")["cls"]
    st = st.drop_duplicates(["trip_id", "stop_id"])
    st["cls"] = st["trip_id"].map(trip_cls)
    st = st.dropna(subset=["cls"])
    st["prio"] = st["cls"].map(_PRIORITY)
    best = st.sort_values("prio", ascending=False).drop_duplicates("stop_id")
    return dict(zip(best["stop_id"], best["cls"]))


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in (s or "net").lower()).strip("-")[:40]


def load_all_gtfs(zip_paths: list[tuple[Path, str]]):
    """[(zip, network)] -> GeoDataFrame EPSG:2154."""
    frames = []
    for path, network in zip_paths:
        try:
            frames.append(stops_from_gtfs_zip(path, network))
        except (ValueError, zipfile.BadZipFile) as e:
            log.warning("GTFS ignoré (%s): %s", path.name, e)
    if not frames:
        return None
    return points_from_lonlat(pd.concat(frames, ignore_index=True))
