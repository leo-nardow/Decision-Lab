"""Ingestion GBFS : stations (station_information) et véhicules libres (free_bike_status)."""
from __future__ import annotations

import logging

import pandas as pd
import requests

from src.geo import points_from_lonlat
from src.ingest.pan import HEADERS, TIMEOUT

log = logging.getLogger(__name__)


def classify_gbfs(title: str, rules: list[dict]) -> str:
    t = (title or "").lower()
    for rule in rules:
        if any(m.lower() in t for m in rule["match"]):
            return rule["type"]
    return "autre"


def _get(url: str):
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def resolve_feeds(discovery_url: str) -> dict[str, str]:
    """gbfs.json (auto-discovery) -> {nom_du_feed: url}. Gère les versions 1.x, 2.x et 3.x."""
    data = _get(discovery_url).get("data", {})
    feeds = data.get("feeds")
    if feeds is None:  # v1/v2 : data = {"fr": {"feeds": [...]}}
        lang = next(iter(data.values()), {})
        feeds = lang.get("feeds", [])
    return {f["name"]: f["url"] for f in feeds if "name" in f and "url" in f}


def _text(value) -> str | None:
    """GBFS 3.x : les noms sont des listes [{text, language}]."""
    if isinstance(value, list) and value:
        return value[0].get("text")
    return value


def parse_station_information(payload: dict) -> pd.DataFrame:
    stations = payload.get("data", {}).get("stations", [])
    rows = [
        {
            "sid": s.get("station_id"),
            "name": _text(s.get("name")),
            "lat": s.get("lat"),
            "lon": s.get("lon"),
            "capacity": s.get("capacity"),
        }
        for s in stations
    ]
    return pd.DataFrame(rows, columns=["sid", "name", "lat", "lon", "capacity"])


def parse_free_bikes(payload: dict) -> pd.DataFrame:
    data = payload.get("data", {})
    bikes = data.get("bikes", data.get("vehicles", []))
    rows = [
        {"sid": b.get("bike_id", b.get("vehicle_id")), "name": None,
         "lat": b.get("lat"), "lon": b.get("lon"), "capacity": 1}
        for b in bikes
    ]
    return pd.DataFrame(rows, columns=["sid", "name", "lat", "lon", "capacity"])


def stops_from_feed(discovery_url: str, network: str, stop_type: str) -> pd.DataFrame:
    """Renvoie les stations d'un flux GBFS (repli sur les véhicules libres si pas de stations)."""
    feeds = resolve_feeds(discovery_url)
    df = pd.DataFrame()
    if "station_information" in feeds:
        df = parse_station_information(_get(feeds["station_information"]))
    elif "free_bike_status" in feeds or "vehicle_status" in feeds:
        url = feeds.get("free_bike_status") or feeds["vehicle_status"]
        df = parse_free_bikes(_get(url))
    if df.empty:
        return df
    df = df.dropna(subset=["lat", "lon"])
    slug = "".join(c if c.isalnum() else "-" for c in network.lower()).strip("-")[:40]
    return pd.DataFrame({
        "id": "gbfs:" + slug + ":" + df["sid"].astype(str),
        "name": df["name"],
        "type": stop_type,
        "source": "gbfs",
        "network": network,
        "capacity": pd.to_numeric(df["capacity"], errors="coerce"),
        "lon": df["lon"].astype(float),
        "lat": df["lat"].astype(float),
    }).drop_duplicates("id")


def load_all_gbfs(feeds: list[tuple[str, str, str]]):
    """[(discovery_url, network, type)] -> GeoDataFrame EPSG:2154 (ou None)."""
    frames = []
    for url, network, stop_type in feeds:
        try:
            df = stops_from_feed(url, network, stop_type)
            if not df.empty:
                frames.append(df)
        except (requests.RequestException, ValueError, KeyError) as e:
            log.warning("Flux GBFS ignoré (%s): %s", network, e)
    if not frames:
        return None
    return points_from_lonlat(pd.concat(frames, ignore_index=True))
