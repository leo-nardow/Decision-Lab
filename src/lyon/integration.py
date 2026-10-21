"""Typed mobility places, source relationships and instant vehicles kept apart."""

import json
import logging
from pathlib import Path

import geopandas as gpd
import pandas as pd

from src.lyon.geography import load_boundary, select_points
from src.lyon.io import csv_chunks, read_csv
from src.utils.storage import localized, uid, write_json

LOG = logging.getLogger(__name__)

MODE_LABELS = {
    "metro": "Métro", "tram": "Tramway", "bus": "Bus", "trolleybus": "Trolleybus",
    "funicular": "Funiculaire", "rail": "Gares ferroviaires", "velov": "Vélo'v",
    "citiz": "Citiz", "scooter_parking": "Stationnement Dott",
    "shared_bike": "Vélos partagés", "scooter_vehicle": "Trottinettes · instantané",
    "station_car_vehicle": "Voitures Citiz en station · instantané",
    "getaround_vehicle": "Voitures Getaround · instantané",
    "unknown_vehicle": "Véhicules · type non publié",
    "other_carshare": "Autres stations d’autopartage",
    "car_vehicle": "Voitures libres · instantané", "charging": "Recharge électrique",
    "parking": "Parkings", "park_ride": "Parcs relais", "carpool": "Covoiturage",
    "other_transit": "Autres transports",
}
TRANSIT_MODES = {"metro", "tram", "bus", "trolleybus", "funicular", "rail", "other_transit"}
SHARED_MODES = {"velov", "scooter_parking", "shared_bike", "scooter_vehicle"}
MODE_COLORS = {
    "metro": "#9333ea", "tram": "#0891b2", "bus": "#2563eb", "trolleybus": "#1d4ed8",
    "funicular": "#e87924", "rail": "#475569", "velov": "#16a34a", "citiz": "#e11d48",
    "scooter_parking": "#c084fc", "shared_bike": "#65a30d", "scooter_vehicle": "#a855f7",
    "car_vehicle": "#f59e0b", "charging": "#0d9488", "parking": "#64748b",
    "station_car_vehicle": "#fb7185",
    "getaround_vehicle": "#bc00cc", "other_carshare": "#9f1239",
    "unknown_vehicle": "#78716c",
    "park_ride": "#0e7490", "carpool": "#ca8a04", "other_transit": "#64748b",
}


def gtfs_mode(route_type):
    number = int(route_type)
    base = {0: "tram", 1: "metro", 2: "rail", 3: "bus", 7: "funicular", 11: "trolleybus"}
    if number in base:
        return base[number]
    if 100 <= number < 200 or number == 1503:
        return "rail"
    if 200 <= number < 300 or 700 <= number < 800:
        return "bus"
    if 400 <= number < 500:
        return "metro"
    if 800 <= number < 900:
        return "trolleybus"
    if 900 <= number < 1000:
        return "tram"
    if 1400 <= number < 1500:
        return "funicular"
    return "other_transit"


def point_record(source, identifier, name, lat, lon, mode, kind, collected, **extra):
    return dict(
        uid=uid(source["dataset_id"], str(identifier), mode, kind),
        source_id=str(identifier), source_dataset_id=source["dataset_id"], source_key=source["key"],
        operator=source["operator"], network=source["title"], mode=mode,
        mode_label=MODE_LABELS[mode], mobility_subtype=mode, object_kind=kind, name=name,
        latitude=float(lat), longitude=float(lon), parent_id=None, capacity=None,
        availability=None, electric_available=None, docks_available=None,
        collected_at=collected, updated_at=None, availability_at=None,
        source_url=source["url"], licence=source["licence"],
        temporal_status="historical" if source["key"] == "tcl" else "observed",
        vintage="2022" if source["key"] == "tcl" else "date de référence non fournie",
        lines=[], member_ids=[str(identifier)], dedup_method="identifiant source",
        **extra,
    )


def gbfs_documents(result):
    documents = {}
    for feed in result.get("feeds", []):
        documents[feed["feed_name"]] = (
            json.loads(Path(feed["raw_path"]).read_text(encoding="utf-8-sig")), feed,
        )
    return documents


def normalize_gbfs(result):
    source = result["source"]
    documents = gbfs_documents(result)
    result["normalization_issues"] = []
    types = {str(v["vehicle_type_id"]): v for v in
             documents.get("vehicle_types", ({"data": {}}, {}))[0]["data"].get("vehicle_types", [])}
    status_doc, status_meta = documents.get("station_status", ({"data": {}}, {}))
    statuses = {str(v["station_id"]): v for v in status_doc["data"].get("stations", [])}
    rows = []
    info, info_meta = documents.get("station_information", ({"data": {}}, {}))
    for station in info["data"].get("stations", []):
        key = str(station["station_id"])
        virtual = bool(station.get("is_virtual_station", False))
        mode = {"citiz": "citiz", "velov": "velov", "dott": "scooter_parking",
                "clem": "other_carshare"}.get(source["key"])
        if mode is None:
            raise ValueError("Station GBFS d'une source sans adaptateur explicite.")
        status = statuses.get(key, {})
        availability = status.get("num_vehicles_available", status.get("num_bikes_available"))
        available_types = status.get("vehicle_types_available", [])
        if availability is None and available_types:
            availability = sum(v["count"] for v in available_types)
        electric = [v["count"] for v in available_types if types.get(str(v["vehicle_type_id"]), {}).get(
            "propulsion_type") in ("electric_assist", "electric")]
        capacity = station.get("capacity")
        if capacity is None and station.get("vehicle_capacity"):
            capacity = sum(station["vehicle_capacity"].values())
        row = point_record(
            source, key, localized(station.get("name")), station["lat"], station["lon"],
            mode, "parking_zone" if virtual else "shared_station", info_meta["retrieved_at"])
        row.update(capacity=capacity, availability=availability,
                   electric_available=sum(electric) if electric else None,
                   docks_available=status.get("num_docks_available"),
                   availability_at=status.get("last_reported") or status_doc.get("last_updated"),
                   updated_at=info.get("last_updated"), availability_by_type=available_types,
                   station_is_installed=status.get("is_installed"),
                   station_is_renting=status.get("is_renting"),
                   station_is_returning=status.get("is_returning"),
                   source_system_id=info_meta.get("source_system_id"),
                   capacity_kind="emplacements virtuels" if virtual else "capacite structurelle",
                   vehicle_types=station.get("vehicle_capacity", {}),
                   status_collected_at=status_meta.get("retrieved_at"))
        rows.append(row)
    result["unpositioned_vehicles"] = 0
    for feed_name, list_name in (("vehicle_status", "vehicles"), ("free_bike_status", "bikes")):
        document, metadata = documents.get(feed_name, ({"data": {}}, {}))
        for vehicle in document["data"].get(list_name, []):
            if vehicle.get("lat") is None or vehicle.get("lon") is None:
                result["unpositioned_vehicles"] += 1
                continue  # Preserved in the raw feed; not a positioned observation.
            vehicle_type = types.get(str(vehicle.get("vehicle_type_id")), {})
            factor = vehicle_type.get("form_factor")
            mode = ("car_vehicle" if factor == "car" else "shared_bike" if factor in (
                "bicycle", "cargo_bicycle") else "scooter_vehicle" if factor in (
                "scooter", "scooter_standing", "scooter_seated") else None)
            if mode is None:
                identifier = vehicle.get("vehicle_id", vehicle.get("bike_id"))
                issue = {"code": "unresolved_vehicle_type", "object_id": identifier,
                         "vehicle_type_id": vehicle.get("vehicle_type_id"), "form_factor": factor}
                result["normalization_issues"].append(issue)
                LOG.warning("%s : type non resolu pour le vehicule %s ; conserve explicitement sans type",
                            source["key"], identifier)
                mode = "unknown_vehicle"
            if mode == "car_vehicle" and source["key"] == "citiz":
                mode = "station_car_vehicle"
            elif mode == "car_vehicle" and source["key"] == "getaround":
                mode = "getaround_vehicle"
            identifier = vehicle.get("vehicle_id", vehicle.get("bike_id"))
            description = localized(vehicle_type.get("name")) or "véhicule"
            row = point_record(source, identifier, f"{source['operator']} · {description}",
                               vehicle["lat"], vehicle["lon"], mode, "vehicle", metadata["retrieved_at"])
            row.update(parent_id=vehicle.get("station_id"), updated_at=vehicle.get("last_reported"),
                       availability_at=document.get("last_updated"), is_reserved=vehicle.get("is_reserved"),
                       is_disabled=vehicle.get("is_disabled"), vehicle_type_id=vehicle.get("vehicle_type_id"),
                       source_system_id=metadata.get("source_system_id"),
                       snapshot_at=document.get("last_updated"))
            row.update(return_constraint=vehicle_type.get("return_constraint"),
                       propulsion_type=vehicle_type.get("propulsion_type"))
            rows.append(row)
    if result["normalization_issues"]:
        result.setdefault("report", {})["status"] = "partial"
        source["status"] = "partial"
    return rows


def gtfs_stop_routes(folder, stop_ids):
    pairs = []
    for chunk in csv_chunks(folder / "stop_times.csv", usecols=["stop_id", "trip_id"]):
        selected = chunk.loc[chunk.stop_id.isin(stop_ids)]
        if not selected.empty:
            pairs.append(selected.drop_duplicates())
    if not pairs:
        return pd.DataFrame(columns=["stop_id", "route_id", "route_type", "route_short_name"])
    pairs = pd.concat(pairs).drop_duplicates()
    trip_ids = set(pairs.trip_id)
    trips = []
    for chunk in csv_chunks(folder / "trips.csv", usecols=["trip_id", "route_id"]):
        selected = chunk.loc[chunk.trip_id.isin(trip_ids)]
        if not selected.empty:
            trips.append(selected)
    routes = read_csv(folder / "routes.csv")
    return pairs.merge(pd.concat(trips), on="trip_id").merge(routes, on="route_id").drop_duplicates(
        ["stop_id", "route_id"])


def bounded_name_groups(frame, max_diameter=150):
    """Same name and mode, explicit 150 m maximum diameter; no chain clustering."""
    groups = []
    for _, named in frame.groupby(["stop_name", "mode"], dropna=False, sort=False):
        projected = named.to_crs("EPSG:2154")
        partitions = []
        for index in named.index:
            target = next((part for part in partitions if all(
                projected.loc[index].geometry.distance(projected.loc[other].geometry) <= max_diameter
                for other in part)), None)
            if target is None:
                partitions.append([index])
            else:
                target.append(index)
        groups.extend(partitions)
    return groups


def normalize_gtfs(result, boundary):
    source = result["source"]
    folder = Path(result["report"]["output_path"])
    stops = read_csv(folder / "stops.csv")
    valid = stops.stop_lat.notna() & stops.stop_lon.notna()
    places = select_points(stops.loc[valid], boundary, "stop_lat", "stop_lon")
    places = places.loc[places.location_type.fillna("0").isin(["0", "1"])].copy()
    routes = gtfs_stop_routes(folder, set(places.stop_id))
    routes["mode"] = routes.route_type.map(gtfs_mode)
    linked = places.merge(routes, on="stop_id")
    linked = gpd.GeoDataFrame(linked, geometry="geometry", crs="EPSG:4326").reset_index(drop=True)
    if linked.empty:
        raise ValueError("TCL : aucun arret relie a une ligne dans Lyon.")
    linked["parent_station"] = linked.get("parent_station", pd.Series(dtype="string")).fillna("")
    explicit = linked.parent_station.ne("")
    groups = []
    for _, group in linked.loc[explicit].groupby(["parent_station", "mode"]):
        groups.append((group, "parent GTFS explicite", str(group.iloc[0].parent_station)))
    for indices in bounded_name_groups(linked.loc[~explicit]):
        group = linked.loc[indices]
        groups.append((group, "nom exact et mode identique, diametre <=150 m", "name-" + uid(
            sorted(group.stop_id.unique().tolist()))[:20]))
    rows = []
    for group, method, physical_id in groups:
        representative = group.iloc[0]
        parent = places.loc[places.stop_id.eq(physical_id)]
        if not parent.empty:
            representative = parent.iloc[0]
        mode = group.iloc[0]["mode"]
        row = point_record(
            source, physical_id, representative.stop_name,
            representative.stop_lat, representative.stop_lon, mode, "public_transport_stop",
            result["report"]["retrieved_at"])
        row.update(
            parent_id=physical_id if method == "parent GTFS explicite" else None,
            lines=sorted(group.route_short_name.dropna().unique().tolist()),
            route_ids=sorted(group.route_id.unique().tolist()),
            member_ids=sorted(group.stop_id.unique().tolist()), dedup_method=method,
            updated_at="2022-04-15", source_period_start="2022-04-14", source_period_end="2022-07-12",
        )
        rows.append(row)
    return rows


def normalize_geojson(result):
    source = result["source"]
    frame = gpd.read_file(result["document_path"]).to_crs("EPSG:4326")
    if source["key"] == "districts":
        result["administrative_geometries"] = len(frame)
        return []
    if not frame.geom_type.eq("Point").all():
        raise ValueError(f"Geometries non ponctuelles dans {source['key']}, adaptateur requis.")
    rows = []
    for index, feature in frame.iterrows():
        p = feature.drop("geometry").to_dict()
        kind, mode = "infrastructure", source["key"]
        if mode == "rail":
            identifier, name = p.get("codes_uic") or p.get("id"), p["nom"]
            capacity, updated = None, None
            kind = "rail_station"
        elif mode == "charging":
            identifier = p.get("id_station_itinerance") or p.get("id_station_local")
            if not identifier:
                raise ValueError("IRVE sans identifiant de station : pas de fusion conjecturale.")
            name, capacity, updated = p["nom_station"], p.get("nbre_pdc"), p.get("date_maj")
            kind = "charging_station"
        elif mode == "parking":
            if p.get("avancement") != "Existant":
                continue
            identifier, name, capacity, updated = p["idparking"], p["nom"], p.get("capacite"), None
            parking_type = str(p.get("typeparking", "")).lower()
            if parking_type.startswith("p+r") or "relais" in parking_type or "relais" in str(p.get("vocation", "")).lower():
                mode = "park_ride"
            kind = "parking"
        elif mode == "carpool":
            if p.get("ouvert") is not True:
                continue
            identifier, name = p["identifiant"], p["nom_lieu"]
            capacity, updated = p.get("nbre_pl"), p.get("datemaj") or p.get("date_maj")
            kind = "carpool_site"
        else:
            raise ValueError("Source geographique sans adaptateur.")
        row = point_record(source, identifier, name, feature.geometry.y, feature.geometry.x,
                           mode, kind, result["retrieved_at"])
        row.update(capacity=None if pd.isna(capacity) else capacity,
                   updated_at=None if pd.isna(updated) else str(updated))
        if source["key"] == "charging":
            row.update(operator=p.get("nom_operateur") or source["operator"],
                       connector_ids=[p.get("id_pdc_itinerance") or p.get("id_pdc_local")],
                       power_kw=p.get("puissance_nominale"), access_condition=p.get("condition_acces"))
        rows.append(row)
    if source["key"] == "charging" and rows:
        merged = []
        for _, group in pd.DataFrame(rows).groupby("uid"):
            row = group.iloc[0].to_dict()
            row["connector_ids"] = sorted({v for ids in group.connector_ids for v in ids if v})
            row["capacity"] = pd.to_numeric(group.capacity, errors="raise").max()
            if pd.isna(row["capacity"]):
                row["capacity"] = None
            row["dedup_method"] = "identifiant station IRVE ; capacite repetee non additionnee"
            merged.append(row)
        return merged
    return rows


def build_consolidated(root, manifest):
    config = json.loads((root / "data" / "metadata" / "lyon_config.json").read_text())
    boundary = load_boundary(root / config["boundary_path"])
    rows = []
    for key, result in manifest["results"].items():
        if result["report"]["status"] == "failed":
            continue
        if key == "tcl":
            source_rows = normalize_gtfs(result, boundary)
        elif result["source"]["format"] == "gbfs":
            source_rows = normalize_gbfs(result)
        else:
            source_rows = normalize_geojson(result)
        if source_rows:
            local = select_points(pd.DataFrame(source_rows), boundary)
            result["local_objects"] = len(local)
            rows.extend(local.drop(columns="geometry").to_dict("records"))
        else:
            result["local_objects"] = 0
    if not rows:
        raise ValueError("Aucune source lyonnaise consolidee ; consulter le rapport.")
    points = select_points(pd.DataFrame(rows), boundary).reset_index(drop=True)
    districts_result = manifest["results"].get("districts", {})
    if districts_result.get("document_path"):
        districts = gpd.read_file(districts_result["document_path"]).to_crs(points.crs)
        districts["district"] = districts["insee"].astype(str).str[-1]
        matches = gpd.sjoin(points[["geometry"]], districts[["district", "geometry"]],
                           how="left", predicate="covered_by")
        assigned = matches.sort_values("district").loc[lambda f: ~f.index.duplicated()]
        points["district"] = assigned["district"].reindex(points.index)
    # A point is an object, never a trip, route, connector or historical snapshot.
    if points.uid.duplicated().any():
        raise ValueError("Identifiants consolides dupliques, resolution necessaire.")
    folder = root / "data" / "processed" / "lyon_mobility" / manifest["run_id"]
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / "mobility_points.geojson", json.loads(points.to_json(drop_id=True)))
    table = points.drop(columns="geometry").copy()
    for column in table:
        if table[column].map(lambda value: isinstance(value, (list, dict))).any():
            table[column] = table[column].map(lambda value: json.dumps(value, ensure_ascii=False)
                                              if isinstance(value, (list, dict)) else value)
    table.to_csv(folder / "mobility_points.csv", index=False)
    coverage = [{
        "source_key": key, "source": result["source"]["title"],
        "status": result["report"]["status"],
        "temporal": result["source"]["temporal"], "licence": result["source"]["licence"],
        "local_objects": result.get("local_objects"), "url": result["source"]["url"],
        "collected_at": result.get("retrieved_at") or result["report"].get("retrieved_at"),
        "administrative_geometries": result.get("administrative_geometries"),
        "error": result["report"].get("error"),
    } for key, result in manifest["results"].items()]
    write_json(folder / "coverage.json", coverage)
    write_json(folder / "summary.json", {
        "objects": len(points), "counts_by_kind": points.object_kind.value_counts().to_dict(),
        "counts_by_mode": points["mode"].value_counts().to_dict(),
        "commune": "69123", "historical_sources": ["TCL 2022"],
    })
    return folder


def load_enriched(data_dir, boundary):
    data_dir = Path(data_dir)
    path = data_dir / "metadata" / "lyon_ingestion" / "latest.json"
    if not path.exists():
        return None
    manifest = json.loads(path.read_text(encoding="utf-8"))
    folder = data_dir / "processed" / "lyon_mobility" / manifest["run_id"]
    document = json.loads((folder / "mobility_points.geojson").read_text(encoding="utf-8"))
    points = gpd.GeoDataFrame.from_features(document["features"], crs="EPSG:4326")
    if points.uid.duplicated().any():
        raise ValueError("Doublons dans la consolidation lyonnaise.")
    points = select_points(points, boundary).reset_index(drop=True)
    points["station_uid"] = points.uid
    points["station_name"] = points["name"]
    points["operator_name"] = points.operator
    points["network_name"] = points.network
    points["retrieved_at"] = points.collected_at
    points["source_resource_id"] = points.source_key
    points["mobility_type"] = points.mode_label
    points["transport_modes"] = points["mode"].map({
        "metro": "metro", "tram": "tramway", "rail": "train", "bus": "bus",
        "funicular": "funiculaire", "trolleybus": "trolleybus",
    }).fillna("non applicable")
    points["category"] = "infrastructure"
    points.loc[points["mode"].isin(TRANSIT_MODES), "category"] = "gtfs"
    points.loc[points["mode"].isin(["velov", "scooter_parking", "shared_bike", "other_carshare"]),
               "category"] = "gbfs"
    points.loc[points["mode"].eq("citiz"), "category"] = "citiz"
    stations = points.loc[points.object_kind.ne("vehicle")].copy()
    vehicles = points.loc[points.object_kind.eq("vehicle")].copy()
    vehicles["source_vehicle_id"] = vehicles.source_id
    coverage = json.loads((folder / "coverage.json").read_text(encoding="utf-8"))
    available_categories = set(stations.category)
    stations.attrs["available_categories"] = available_categories
    rows = []
    for key, result in manifest["results"].items():
        source = result["source"]
        rows.append(dict(
            source_dataset_id=source["dataset_id"], dataset_title=source["title"],
            format=source["format"], retrieved_at=result["report"].get("retrieved_at") or result.get("retrieved_at"),
            status=result["report"]["status"], source_url=source["url"], source_key=key,
            temporal_status=source["temporal"], licence=source["licence"],
        ))
    warnings = [
        "TCL : referentiel HISTORIQUE avril-juillet 2022 ; le GTFS actuel retourne HTTP 401. "
        "Desactiver l'archive pour ne voir que les autres sources. Pas de garantie de l'offre TCL actuelle.",
        "Snapshots GBFS et referentiels de dates differentes ; les disponibilites ne sont pas une offre permanente.",
        "Trolleybus non distingue dans le GTFS TCL (route_type bus) ; aucune classification conjecturale.",
        "Le referentiel SNCF compte des gares physiques, pas les lignes ou compagnies qui les desservent.",
    ]
    for row in coverage:
        if row["status"] == "failed":
            warnings.append(f"Donnee indisponible : {row['source']} — {row['error']}")
    for key, result in manifest["results"].items():
        if result.get("unpositioned_vehicles"):
            warnings.append(f"{key} : {result['unpositioned_vehicles']} vehicules sans position conserves en source, pas sur la carte.")
        if result.get("normalization_issues"):
            warnings.append(f"{key} : {len(result['normalization_issues'])} vehicules du flux ont un type "
                            "non resolu (relation vehicle_status / vehicle_types). Ils restent "
                            "explicitement de type non publie, sans supposer une voiture ni une station.")
    return dict(stations=stations, vehicles=vehicles, points=points, coverage=coverage,
                reports=pd.DataFrame(rows), warnings=warnings, manifest=manifest)
