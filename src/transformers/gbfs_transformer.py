import re
from collections import defaultdict
from dataclasses import replace

from src.api.transport_api import citiz_evidence, confirmed_citiz
from src.utils.storage import TABLES, localized, timestamp, uid, write_csv, write_json


def relational_tables(document, output, feed_name, source):
    """Preserve nested values as JSON AND expose every nested collection relationally."""
    tables = defaultdict(list)

    def visit(value, path, parent=None, index=None):
        row_id = uid(source, feed_name, path, parent, index)
        row = {
            "_etl_row_uid": row_id, "_etl_parent_uid": parent, "_etl_index": index,
            **{"_etl_" + key: val for key, val in source.items()},
        }
        if isinstance(value, dict):
            if any(str(key).startswith("_etl_") for key in value):
                raise ValueError("Champ GBFS utilisant le prefixe reserve _etl_")
            row.update(value)
        else:
            row["value"] = value
        tables[path].append(row)
        items = value.items() if isinstance(value, dict) else [("items", value)]
        for key, child in items:
            if isinstance(child, list):
                for child_index, entry in enumerate(child):
                    visit(entry, path + (str(key),), row_id, child_index)
            elif isinstance(child, dict):
                visit(child, path + (str(key),), row_id, 0)

    visit(document, ())
    counts = {}
    manifest = []
    for path, rows in tables.items():
        label = "__".join((feed_name,) + path)
        safe = re.sub(r"[^a-zA-Z0-9_-]", "_", label)[:64]
        name = safe + "_" + uid(label)[:10]
        counts[name] = write_csv(output / (name + ".csv"), rows)
        manifest.append({
            "file": name + ".csv", "json_path": list(path), "rows": counts[name],
            "columns": list(dict.fromkeys(key for row in rows for key in row)),
        })
    write_json(output / (uid(feed_name)[:16] + "_tables.json"), {"feed": feed_name, "tables": manifest})
    return counts


def integer_sum(row, total_keys, collection):
    for key in total_keys:
        if row.get(key) is not None:
            return row[key]
    items = row.get(collection)
    if isinstance(items, list) and items and all(item.get("count") is not None for item in items):
        return sum(item["count"] for item in items)
    return None


def transform_gbfs(systems, output, normalized, context, citiz_only=False):
    normalized_rows = {name: [] for name in TABLES}
    counts = {}
    evidence = []
    feed_records = []
    for system in systems:
        feeds = system["feeds"]
        info = feeds.get("system_information", ({"data": {}}, None))[0]["data"]
        proof = citiz_evidence(context.dataset, context.resource, info)
        # A title alone is a candidate, not a confirmed Citiz operator.
        confirmed = confirmed_citiz(proof)
        evidence.append({
            "system_id": system["system_id"], "is_citiz": confirmed,
            "evidence": proof, "url": system["url"],
        })
        ctx = replace(context, system_id=str(system["system_id"]), is_citiz=confirmed)
        system_dir = output / uid(ctx.system_id)[:24]
        for name, (document, download) in feeds.items():
            source = {**ctx.source(), "retrieved_at": download.retrieved_at}
            feed_counts = relational_tables(document, system_dir, name, source)
            counts.update({str(system_dir.name + "/" + key): val for key, val in feed_counts.items()})
            feed_records.append({
                **source, "feed_name": name, "source_url": download.final_url,
                "format_version": document.get("version", "1.0"),
                "feed_timestamp": timestamp(document.get("last_updated")),
                "ttl": document.get("ttl"), "sha256": download.sha256,
                "download_status": download.status, "raw_path": download.path,
                "rows": sum(feed_counts.values()),
            })
        if citiz_only and not confirmed:
            continue
        operator = localized(info.get("operator")) or ctx.operator
        network = localized(info.get("name")) or ctx.dataset.get("title")
        subtypes = ctx.dataset.get("sub_types") or []
        types_document = feeds.get("vehicle_types", ({"data": {}}, None))[0]
        types = {
            str(item["vehicle_type_id"]): item.get("form_factor")
            for item in types_document["data"].get("vehicle_types", []) if "vehicle_type_id" in item
        }
        factors = sorted({value for value in types.values() if value})
        mobility_type = factors[0] if len(factors) == 1 else (
            "mixed" if factors else (subtypes[0] if len(subtypes) == 1 else None)
        )
        retained = set()
        all_stations = set()
        if "station_information" in feeds:
            document, download = feeds["station_information"]
            for row in document["data"].get("stations", []):
                identifier = row.get("station_id")
                if identifier is None or identifier == "":
                    ctx.issue("station_information", None, "station_id absent")
                    continue
                identifier = str(identifier)
                if identifier in all_stations:
                    raise ValueError(f"station_id GBFS duplique: {identifier}")
                all_stations.add(identifier)
                lat, lon = ctx.location(row, table="station_information", identifier=identifier)
                if not ctx.inside(lat, lon):
                    continue
                retained.add(identifier)
                normalized_rows["mobility_stations"].append({
                    **ctx.source(), "retrieved_at": download.retrieved_at,
                    "station_uid": ctx.entity_uid("station", identifier),
                    "source_station_id": identifier, "operator_name": operator,
                    "network_name": network, "mobility_type": mobility_type,
                    "station_kind": "gbfs_virtual_station" if row.get("is_virtual_station") else "gbfs_station",
                    "station_name": localized(row.get("name")), "latitude": lat, "longitude": lon,
                    "capacity": row.get("capacity"), "is_citiz": confirmed, "source_format": "GBFS",
                })
        if "station_status" in feeds:
            document, download = feeds["station_status"]
            for row in document["data"].get("stations", []):
                identifier = row.get("station_id")
                if identifier is None or identifier == "":
                    ctx.issue("station_status", None, "station_id absent")
                    continue
                identifier = str(identifier)
                if identifier not in all_stations:
                    ctx.issue("station_status", identifier, "Etat sans station_information correspondante")
                if ctx.bbox and identifier not in retained:
                    continue
                normalized_rows["mobility_station_status"].append({
                    **ctx.source(), "retrieved_at": download.retrieved_at,
                    "station_uid": ctx.entity_uid("station", identifier),
                    "vehicles_available": integer_sum(
                        row, ("num_vehicles_available", "num_bikes_available"), "vehicle_types_available"
                    ),
                    "docks_available": integer_sum(
                        row, ("num_docks_available",), "vehicle_docks_available"
                    ),
                    "is_installed": row.get("is_installed"), "is_renting": row.get("is_renting"),
                    "is_returning": row.get("is_returning"),
                    "status_timestamp": timestamp(row.get("last_reported")),
                    "feed_timestamp": timestamp(document.get("last_updated")),
                })
        vehicle_feed = "vehicle_status" if "vehicle_status" in feeds else "free_bike_status"
        if vehicle_feed in feeds:
            document, download = feeds[vehicle_feed]
            vehicles = document["data"].get("vehicles", document["data"].get("bikes", []))
            identifiers = set()
            for row in vehicles:
                identifier = row.get("vehicle_id", row.get("bike_id"))
                if identifier is None or identifier == "":
                    ctx.issue(vehicle_feed, None, "Identifiant vehicule absent")
                    continue
                identifier = str(identifier)
                if identifier in identifiers:
                    raise ValueError(f"Identifiant vehicule duplique: {identifier}")
                identifiers.add(identifier)
                station_id = row.get("station_id")
                station_id = str(station_id) if station_id is not None else None
                if station_id and station_id not in all_stations:
                    ctx.issue(vehicle_feed, identifier, f"Reference station inconnue: {station_id}")
                # Station-based vehicles may legitimately omit coordinates.
                if row.get("lat") is None and row.get("lon") is None and station_id:
                    lat, lon = None, None
                else:
                    lat, lon = ctx.location(row, table=vehicle_feed, identifier=identifier)
                if not ctx.inside(lat, lon) and station_id not in retained:
                    continue
                normalized_rows["mobility_vehicles"].append({
                    **ctx.source(), "retrieved_at": download.retrieved_at,
                    "vehicle_uid": ctx.entity_uid("vehicle", identifier),
                    "source_vehicle_id": identifier,
                    "station_uid": ctx.entity_uid("station", station_id),
                    "vehicle_type_id": row.get("vehicle_type_id"),
                    "mobility_type": types.get(str(row.get("vehicle_type_id")), mobility_type),
                    "latitude": lat, "longitude": lon,
                    "is_reserved": row.get("is_reserved"), "is_disabled": row.get("is_disabled"),
                    "is_citiz": confirmed, "status_timestamp": timestamp(row.get("last_reported")),
                })
    normalized_counts = {
        name: write_csv(normalized / (name + ".csv"), rows, TABLES[name])
        for name, rows in normalized_rows.items()
    }
    return counts, normalized_counts, evidence, feed_records
