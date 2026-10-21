import csv

from src.utils.storage import TABLES, read_csv, write_csv

REQUIRED_COLUMNS = {
    "stops": {"stop_id"}, "routes": {"route_id"}, "trips": {"route_id", "service_id", "trip_id"},
    "stop_times": {"trip_id", "stop_sequence"},
    "agency": {"agency_name", "agency_url", "agency_timezone"},
}


def convert_sources(files, output, context):
    counts = {}
    extra = {
        "_etl_dataset_id": context.dataset_id,
        "_etl_resource_id": context.resource_id,
        "_etl_retrieved_at": context.retrieved_at,
    }
    for name, path in files.items():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            fields = reader.fieldnames
            if not fields or len(set(fields)) != len(fields) or any(not field for field in fields):
                raise ValueError(f"En-tete CSV invalide: {path}")
            if set(fields) & set(extra):
                raise ValueError(f"Colonnes reservees _etl_ dans {path}")
            missing = REQUIRED_COLUMNS.get(name, set()) - set(fields)
            if missing:
                raise ValueError(f"Colonnes GTFS manquantes dans {name}: {sorted(missing)}")

            def rows():
                for number, row in enumerate(reader, 2):
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError(f"Ligne CSV incomplete ou trop longue: {path}:{number}")
                    yield {**row, **extra}

            counts[name] = write_csv(output / (name + ".csv"), rows(), fields + list(extra))
    for name in ("agency", "routes", "trips", "stop_times"):
        if name not in files:
            context.issue(name, None, "Table GTFS principale absente")
    if "calendar" not in files and "calendar_dates" not in files:
        context.issue("calendar", None, "Aucune table de calendrier")
    return counts


def transform_gtfs(files, output, normalized, context):
    counts = convert_sources(files, output, context)
    agencies = {}
    if "agency" in files:
        agencies = {row.get("agency_id", ""): row.get("agency_name") for row in read_csv(files["agency"])}
    sole_agency = next(iter(agencies.values())) if len(agencies) == 1 else None
    seen = set()

    def stations():
        if "stops" not in files:
            return
        for row in read_csv(files["stops"]):
            identifier = row.get("stop_id")
            if not identifier:
                context.issue("stops", None, "stop_id absent; uniquement conserve en source")
                continue
            if identifier in seen:
                raise ValueError(f"stop_id duplique dans la meme ressource: {identifier}")
            seen.add(identifier)
            lat, lon = context.location(row, "stop_lat", "stop_lon", "stops", identifier)
            if not context.inside(lat, lon):
                continue
            location_type = row.get("location_type") or "0"
            yield {
                **context.source(), "station_uid": context.entity_uid("station", identifier),
                "source_station_id": identifier, "operator_name": sole_agency,
                "network_name": context.dataset.get("title"), "mobility_type": "public_transit",
                "station_kind": "gtfs_stop", "location_type": location_type,
                "parent_station_uid": context.entity_uid("station", row.get("parent_station")),
                "station_name": row.get("stop_name"), "latitude": lat, "longitude": lon,
                "capacity": None, "is_citiz": context.is_citiz, "source_format": "GTFS",
            }

    normalized_counts = {}
    normalized_counts["mobility_stations"] = write_csv(
        normalized / "mobility_stations.csv", stations(), TABLES["mobility_stations"]
    )

    def routes():
        identifiers = set()
        if "routes" not in files:
            return
        for row in read_csv(files["routes"]):
            identifier = row.get("route_id")
            if not identifier:
                context.issue("routes", None, "route_id absent")
                continue
            if identifier in identifiers:
                raise ValueError(f"route_id duplique: {identifier}")
            identifiers.add(identifier)
            yield {
                "route_uid": context.entity_uid("route", identifier),
                "source_dataset_id": context.dataset_id,
                "source_resource_id": context.resource_id,
                "operator_name": agencies.get(row.get("agency_id", ""), sole_agency),
                "source_route_id": identifier,
                "route_name": row.get("route_long_name") or row.get("route_short_name"),
                "route_type": row.get("route_type"), "retrieved_at": context.retrieved_at,
            }

    normalized_counts["mobility_routes"] = write_csv(
        normalized / "mobility_routes.csv", routes(), TABLES["mobility_routes"]
    )
    return counts, normalized_counts
