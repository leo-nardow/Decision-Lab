import csv
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def timestamp(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"Horodatage sans fuseau horaire: {value!r}")
    return parsed.astimezone(timezone.utc).isoformat()


def uid(*parts):
    return hashlib.sha256(
        json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def resource_identifier(resource):
    for field in ("datagouv_id", "id"):
        if resource.get(field) is not None and resource[field] != "":
            return str(resource[field])
    return uid(resource.get("original_url"), resource.get("url"))


def canonical_url(url):
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ValueError(f"URL HTTP(S) invalide: {url!r}")
    # Queries are significant (tokens, territories, versions); do not remove them.
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", parts.query, ""))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return value


def write_csv(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fields is None:
        rows = list(rows)
        fields = list(dict.fromkeys(key for row in rows for key in row))
    tmp = path.with_suffix(".csv.part")
    count = 0
    try:
        with tmp.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
            writer.writeheader()
            for row in rows:
                writer.writerow({key: cell(value) for key, value in row.items()})
                count += 1
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return count


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def coordinates(lat, lon):
    if lat in (None, "") or lon in (None, ""):
        return None, None
    latitude, longitude = float(lat), float(lon)
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise ValueError(f"Coordonnees non finies: {lat}, {lon}")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError(f"Coordonnees hors WGS84: {lat}, {lon}")
    return latitude, longitude


def localized(value):
    if isinstance(value, list):
        candidates = [item for item in value if isinstance(item, dict) and "text" in item]
        preferred = next((item for item in candidates if item.get("language") == "fr"), None)
        return (preferred or (candidates[0] if candidates else {})).get("text")
    return value


STATIONS = [
    "station_uid", "source_dataset_id", "source_resource_id", "source_system_id",
    "source_station_id", "operator_name", "network_name", "mobility_type",
    "station_kind", "location_type", "parent_station_uid", "station_name",
    "latitude", "longitude", "capacity", "is_citiz", "source_format", "retrieved_at",
]
ROUTES = [
    "route_uid", "source_dataset_id", "source_resource_id", "operator_name",
    "source_route_id", "route_name", "route_type", "retrieved_at",
]
STATUS = [
    "station_uid", "source_dataset_id", "source_resource_id", "source_system_id",
    "vehicles_available", "docks_available", "is_installed", "is_renting",
    "is_returning", "status_timestamp", "feed_timestamp", "retrieved_at",
]
VEHICLES = [
    "vehicle_uid", "source_dataset_id", "source_resource_id", "source_system_id",
    "source_vehicle_id", "station_uid", "vehicle_type_id", "mobility_type",
    "latitude", "longitude", "is_reserved", "is_disabled", "is_citiz",
    "status_timestamp", "retrieved_at",
]
TABLES = {
    "mobility_stations": STATIONS,
    "mobility_routes": ROUTES,
    "mobility_station_status": STATUS,
    "mobility_vehicles": VEHICLES,
}
