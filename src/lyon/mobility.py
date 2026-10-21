"""Latest source snapshots, parent-aware GTFS stops, no inferred coverage."""

import json
import re
import unicodedata
from pathlib import Path

import geopandas as gpd
import pandas as pd

from src.lyon.geography import select_points
from src.lyon.io import csv_chunks, read_csv
from src.utils.storage import TABLES

MODE_NAMES = {"0": "tramway", "1": "metro", "2": "train", "3": "bus",
              "4": "bateau", "5": "tramway a cable", "6": "telepherique", "7": "funiculaire"}


def _mode(value):
    if value in MODE_NAMES:
        return MODE_NAMES[value]
    number = int(value)
    if 100 <= number < 200:
        return "train"
    if 400 <= number < 500:
        return "metro"
    if 700 <= number < 800 or 200 <= number < 300:
        return "bus"
    if 900 <= number < 1000:
        return "tramway"
    return f"GTFS {value}"


def load_snapshots(data_dir):
    """Select a complete run per dataset, including removal in empty snapshots."""
    data_dir = Path(data_dir)
    reports = []
    warnings = []
    for summary in sorted((data_dir / "metadata" / "runs").glob("*/summary.json")):
        run = json.loads(summary.read_text(encoding="utf-8-sig"))
        path = summary.parent / "ingestion_report.csv"
        report = read_csv(path)
        successful = report.loc[report.status.isin(["success", "partial"])].copy()
        successful["run_id"] = summary.parent.name
        successful["finished_at"] = run["finished_at"]
        reports.append(successful)
    frames = {name: [] for name in TABLES}
    if not reports:
        warnings.append("Aucun run de mobilite termine : couches de mobilite sans observations.")
        return {n: pd.DataFrame(columns=c + ["ingestion_run_id"]) for n, c in TABLES.items()}, pd.DataFrame(), warnings
    reports = pd.concat(reports, ignore_index=True).sort_values(["finished_at", "run_id"])
    selected = reports.drop_duplicates(["source_dataset_id", "format"], keep="last")
    # Keep all successful resources of the chosen dataset snapshot.
    selected = reports.merge(selected[["source_dataset_id", "format", "run_id"]],
                             on=["source_dataset_id", "format", "run_id"], how="inner")
    for run_id, sources in selected.groupby("run_id"):
        folder = data_dir / "processed" / "normalized" / run_id
        for name in TABLES:
            frame = read_csv(folder / f"{name}.csv")
            keep = pd.Series(False, index=frame.index)
            for row in sources.itertuples():
                mask = frame.source_dataset_id.eq(row.source_dataset_id)
                if "source_format" in frame:
                    mask &= frame.source_format.str.lower().eq(row.format)
                elif name == "mobility_routes" and row.format != "gtfs":
                    continue
                elif name in ("mobility_station_status", "mobility_vehicles") and row.format != "gbfs":
                    continue
                keep |= mask
            frame = frame.loc[keep].copy()
            frame["ingestion_run_id"] = run_id
            frames[name].append(frame)
    tables = {}
    for name, parts in frames.items():
        table = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=TABLES[name])
        identifier = "station_uid" if name in ("mobility_stations", "mobility_station_status") else (
            "route_uid" if name == "mobility_routes" else "vehicle_uid")
        table = table.sort_values("retrieved_at").drop_duplicates(identifier, keep="last")
        tables[name] = table
    if selected.status.eq("partial").any():
        warnings.append("Au moins une source retenue est partielle : voir ingestion_report.")
    warnings.append("Les dates de collecte different selon la source ; aucune offre simultanee globale n'est supposee.")
    return tables, selected, warnings


def _local_output(data_dir, row):
    # Reconstruct from stable IDs, not an absolute path belonging to another machine.
    parent = data_dir / "processed" / "gtfs" / row.source_dataset_id
    candidates = list(parent.glob(f"*/{row.run_id}"))
    for candidate in candidates:
        header = read_csv(candidate / "stops.csv", nrows=1)
        if not header.empty and str(header.iloc[0].get("_etl_resource_id")) == row.source_resource_id:
            return candidate
    return None


def stop_modes(data_dir, reports, stations):
    modes = {}
    warnings = []
    if reports.empty or stations.empty:
        return modes, warnings
    for row in reports.loc[reports.format.eq("gtfs")].itertuples():
        selected = stations.loc[
            stations.source_dataset_id.eq(row.source_dataset_id)
            & stations.source_resource_id.eq(row.source_resource_id)]
        if selected.empty:
            continue
        folder = _local_output(Path(data_dir), row)
        required = ("stop_times.csv", "trips.csv", "routes.csv")
        if folder is None or not all((folder / n).is_file() for n in required):
            warnings.append(f"Modes non relies aux arrets : tables GTFS absentes pour {row.dataset_title}.")
            continue
        ids = set(selected.source_station_id)
        stop_trips = []
        for chunk in csv_chunks(folder / "stop_times.csv", usecols=["stop_id", "trip_id"]):
            stop_trips.append(chunk.loc[chunk.stop_id.isin(ids)].drop_duplicates())
        links = pd.concat(stop_trips, ignore_index=True).drop_duplicates()
        if links.empty:
            continue
        trips = []
        trip_ids = set(links.trip_id)
        for chunk in csv_chunks(folder / "trips.csv", usecols=["trip_id", "route_id"]):
            trips.append(chunk.loc[chunk.trip_id.isin(trip_ids)])
        routes = read_csv(folder / "routes.csv", usecols=["route_id", "route_type"])
        links = links.merge(pd.concat(trips), on="trip_id").merge(routes, on="route_id")
        for stop_id, group in links.groupby("stop_id"):
            modes[(row.source_dataset_id, row.source_resource_id, stop_id)] = ", ".join(
                sorted({_mode(value) for value in group.route_type.dropna()}))
    return modes, warnings


def _clean_name(value):
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode()
    return re.sub(r"\W+", "", text.lower())


def consolidate_stations(stations):
    """Collapse explicit GTFS parents; merge cross-feed records only on exact evidence."""
    frame = stations.copy()
    if frame.empty:
        frame["category"] = pd.Series(dtype="string")
        frame["transport_modes"] = pd.Series(dtype="string")
        return frame
    frame["category"] = "gbfs"
    frame.loc[frame.source_format.str.upper().eq("GTFS"), "category"] = "gtfs"
    frame.loc[frame.is_citiz.fillna("0").eq("1"), "category"] = "citiz"
    frame["physical_key"] = frame.station_uid
    transit = frame.category.eq("gtfs")
    parent = frame.parent_station_uid.notna() & transit
    frame.loc[parent, "physical_key"] = frame.loc[parent, "parent_station_uid"]
    # Entrances, generic nodes and boarding areas are not independent GTFS stops.
    frame = frame.loc[~transit | frame.location_type.fillna("0").isin(["0", "1"])].copy()
    if frame.empty:
        return frame
    frame["is_parent"] = frame.location_type.fillna("").eq("1")
    rows = []
    for _, group in frame.groupby("physical_key", sort=False):
        row = group.sort_values("is_parent", ascending=False).iloc[0].copy()
        row["member_station_uids"] = json.dumps(group.station_uid.tolist())
        row["transport_modes"] = ", ".join(sorted(set(
            ", ".join(group.transport_modes.dropna()).split(", ")) - {""})) or "non relie"
        rows.append(row)
    frame = pd.DataFrame(rows)
    # Do not infer identity from proximity. Exact name AND exact coordinates only.
    frame["cross_feed_key"] = [
        f"{category}:{_clean_name(name)}:{float(lat):.7f}:{float(lon):.7f}"
        if category == "gtfs" and pd.notna(name) else str(key)
        for category, name, lat, lon, key in zip(
            frame.category, frame.station_name, frame.latitude, frame.longitude, frame.physical_key)
    ]
    rows = []
    for _, group in frame.groupby("cross_feed_key", sort=False):
        row = group.iloc[0].copy()
        for column in ("source_dataset_id", "source_resource_id", "network_name",
                       "operator_name", "retrieved_at", "ingestion_run_id", "transport_modes"):
            row[column] = " | ".join(sorted(set(group[column].dropna().astype(str))))
        row["member_station_uids"] = json.dumps([
            identifier for members in group.member_station_uids for identifier in json.loads(members)
        ])
        row["provenance"] = group.drop(columns=["geometry"], errors="ignore").to_json(
            orient="records", force_ascii=False)
        rows.append(row)
    return pd.DataFrame(rows).drop(columns=["is_parent"]).reset_index(drop=True)


def load_mobility(data_dir, boundary):
    tables, reports, warnings = load_snapshots(data_dir)
    from src.lyon.integration import load_enriched
    enriched = load_enriched(data_dir, boundary)
    if enriched is not None:
        enriched["tables"] = tables
        enriched["legacy_reports"] = reports
        return enriched
    # Check coordinates explicitly rather than silently dropping invalid records.
    raw = select_points(tables["mobility_stations"], boundary)
    modes, mode_warnings = stop_modes(data_dir, reports, raw)
    raw["transport_modes"] = [
        modes.get((r.source_dataset_id, r.source_resource_id, r.source_station_id), "non relie")
        for r in raw.itertuples()
    ]
    stations = gpd.GeoDataFrame(consolidate_stations(raw), geometry="geometry", crs="EPSG:4326")
    vehicles = tables["mobility_vehicles"]
    # Station-bound vehicles may have no coordinates; keep in the snapshot table only.
    missing = vehicles.latitude.isna() | vehicles.longitude.isna()
    if missing.any():
        warnings.append(f"{int(missing.sum())} vehicules sans position : exclus de la couche cartographique, conserves en table.")
    positioned = select_points(vehicles.loc[~missing], boundary)
    counts = stations.category.value_counts()
    warnings += mode_warnings
    if counts.get("citiz", 0) == 0:
        warnings.append("Aucune station Citiz observee dans Lyon dans les sources retenues ; offre reelle NON connue.")
    expected = {
        "TCL": {"5de42c4d8b4c417a10e62ec9", "632a56a6a0eb7f886aeacfa5"},
        "Citiz Lyon": {"68017aade8f8b0f5ced063dc"},
        "Velo'v": {"56ec0a73c751df73c4cc7169"},
    }
    available = set(reports.source_dataset_id) if not reports.empty else set()
    absent = [label for label, identifiers in expected.items() if not available & identifiers]
    if absent:
        warnings.append("Inventaire de mobilite incomplet : " + ", ".join(absent)
                        + " non presents dans les collectes actuelles. Les comptages sont des "
                        "observations, pas des totaux de l'offre lyonnaise.")
    warnings.append("GTFS : quais regroupes par parent explicite ; doublons inter-reseaux fusionnes seulement si nom normalise et coordonnees identiques. Autres doublons physiques possibles, total physique exact indisponible.")
    return {"stations": stations, "vehicles": positioned, "tables": tables,
            "reports": reports, "warnings": warnings}
