"""Reproducible grid-centroid routing on the OSM pedestrian graph."""

import copy
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import Point

from src.lyon.integration import normalize_gbfs, normalize_geojson, normalize_gtfs
from src.lyon.geography import select_points
from src.lyon.ingestion import valid_cache

MOBILITY_MODES = {"citiz", "velov", "scooter_parking", "shared_bike", "other_carshare",
                  "metro", "tram", "bus", "trolleybus", "funicular", "rail"}
WALKING_RULES = dict(
    speed_kmh=4.5, limit_seconds=300, limit_metres=375,
    max_connector_m=75, origin="centroide du carreau entier 200 m",
    option="un lieu source deduplique et un mode; ni ligne, ni vehicule individuel",
    zero_population="indice par habitant NULL; comptes de lieux conserves",
    missing_origin="NULL, exclu des taux calculables; jamais assimile a zero option",
    network="OSM, acces pieton explicite, obstacles et sens pietons publies",
    connectors="raccord geometrique centroide/lieu vers arete, <=75 m, inclus dans les 375 m",
    limitations="raccords non verifies sur le terrain (batiments, clotures); "
                "pas de pente, PMR, feux, horaires, disponibilite garantie ou entrees exhaustives",
)


def analysis_places(root, boundary):
    """Keep a 600 m surrounding offer: do not create municipal edge effects."""
    root = Path(root)
    manifest = copy.deepcopy(json.loads(
        (root / "data" / "metadata" / "lyon_ingestion" / "latest.json").read_text()))
    if manifest["results"].get("citiz", {}).get("report", {}).get("status") != "success":
        raise ValueError("Source Citiz valide requise : inconnu n'est pas absence de station.")
    extent = gpd.GeoDataFrame(geometry=boundary.to_crs(2154).buffer(600)).to_crs(4326)
    rows = []
    for key, result in manifest["results"].items():
        if result["report"]["status"] == "failed" or key == "districts":
            continue
        if not valid_cache(result):
            raise ValueError(f"Source {key} modifiee ou incomplete : relancer l'ingestion.")
        if key == "tcl":
            source = normalize_gtfs(result, extent)
        elif result["source"]["format"] == "gbfs":
            source = normalize_gbfs(result)
        else:
            source = normalize_geojson(result)
        rows.extend(r for r in source
                    if r["object_kind"] != "vehicle" and r["mode"] in MOBILITY_MODES)
    points = select_points(pd.DataFrame(rows), extent).reset_index(drop=True)
    if points.uid.duplicated().any():
        raise ValueError("Doublons de lieux dans l'analyse.")
    return points, manifest


def compute_accessibility(cells, points, network):
    cells = cells.to_crs(2154).copy().reset_index(drop=True)
    points = points.to_crs(2154).copy().reset_index(drop=True)
    targets = [network.snap(g, WALKING_RULES["max_connector_m"]) for g in points.geometry]
    origins = [network.snap(g.centroid, WALKING_RULES["max_connector_m"]) for g in cells.geometry]
    routes, counts, modes, archives, citiz = [], [], [], [], []
    relations = []
    current = ~points.temporal_status.eq("historical")
    for i, origin in enumerate(origins):
        if origin is None:
            routes.append(None)
            counts.append(None)
            modes.append(None)
            archives.append(None)
            citiz.append(None)
            continue
        distances = network.distances(origin, WALKING_RULES["limit_metres"])
        routes.append(distances)
        reachable, old = [], []
        for j, target in enumerate(targets):
            if target is None or np.hypot(target["x"]-origin["x"], target["y"]-origin["y"]) > 375:
                continue
            distance = network.distance_to(origin, target, distances)
            if distance <= WALKING_RULES["limit_metres"] + 1e-8:
                (reachable if current.iloc[j] else old).append(j)
                relations.append(dict(cell_id=cells.iloc[i].idcar_200m, place_uid=points.iloc[j].uid,
                                      mode=points.iloc[j]["mode"], historical=not bool(current.iloc[j]),
                                      distance_m=distance, walking_seconds=distance/1.25))
        counts.append(len(reachable))
        modes.append(len(set(points.iloc[reachable]["mode"])))
        archives.append(len(old))
        citiz.append(int(points.iloc[reachable]["mode"].eq("citiz").any()))
    cells["routing_status"] = ["ok" if o is not None else "origine_non_raccordee" for o in origins]
    cells["connector_m"] = [o["connector"] if o else np.nan for o in origins]
    cells["options_5min"] = counts
    cells["modes_5min"] = modes
    cells["historical_options_2022"] = archives
    cells["citiz_covered"] = citiz
    cells["accessibility_index"] = cells.options_5min.div(cells.population.where(cells.population.gt(0)))
    cells["priority_zone"] = cells.modes_5min.le(1) & cells.routing_status.eq("ok")
    points["routing_status"] = ["ok" if t else "lieu_non_raccorde" for t in targets]
    return cells, points, origins, routes, pd.DataFrame(
        relations, columns=["cell_id", "place_uid", "mode", "historical", "distance_m", "walking_seconds"])


def generate_candidates(cells, network, origins, routes, boundary):
    municipal = boundary.to_crs(2154).geometry.iloc[0]
    eligible = cells.boundary_class.eq("inclus") & cells.population.gt(0) & cells.routing_status.eq("ok")
    candidates, seen = [], set()
    for i in cells.index[eligible & cells.citiz_covered.eq(0)]:
        row = cells.loc[i]
        snap = network.candidate_snap(row.geometry.centroid)
        if snap is None:
            continue
        location_metric = Point(snap["x"], snap["y"])
        if not municipal.covers(location_metric) or not row.geometry.covers(location_metric):
            continue
        key = (snap["edge"], round(snap["offset"], 1))
        if key in seen:
            continue
        seen.add(key)
        covered = []
        for j in cells.index[eligible]:
            origin = origins[j]
            if np.hypot(origin["x"]-snap["x"], origin["y"]-snap["y"]) > 375:
                continue
            if network.distance_to(origin, snap, routes[j]) <= 375 + 1e-8:
                covered.append(j)
        newly = [j for j in covered if cells.loc[j, "citiz_covered"] == 0]
        if not newly:
            continue
        location = gpd.GeoSeries([Point(snap["x"], snap["y"])], crs=2154).to_crs(4326).iloc[0]
        candidates.append(dict(
            id="C-" + row.idcar_200m.split("RES200m")[-1], cell_id=row.idcar_200m,
            sector=str(row.get("sector", "Non attribue")),
            name=network.site_names[snap["edge"]], latitude=location.y, longitude=location.x,
            network_edge=snap["edge"], network_offset=snap["offset"],
            type="citiz", status="emplacement theorique sur axe viaire; verification terrain requise",
            priority_zone=bool(row.priority_zone), modes_at_origin=int(row.modes_5min),
            covered_cells=cells.loc[covered, "idcar_200m"].tolist(),
            new_cells=cells.loc[newly, "idcar_200m"].tolist(),
            already_covered_population=float(cells.loc[list(set(covered)-set(newly)), "population"].sum()),
            standalone_new_population=float(cells.loc[newly, "population"].sum()),
            low_service_population=float(cells.loc[[j for j in newly if cells.loc[j, "priority_zone"]],
                                                        "population"].sum()),
            limitation="aucune connaissance du foncier, stationnement, autorisations ou raccordement electrique",
        ))
    return sorted(candidates, key=lambda c: c["id"])
