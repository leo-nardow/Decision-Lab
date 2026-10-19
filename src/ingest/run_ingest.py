"""Point d'entrée : python -m src.ingest.run_ingest --config config/zone.yaml"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import geopandas as gpd
import pandas as pd

from src.config import load_config
from src.geo import clip_to_bbox, dedupe_close_points
from src.ingest import filosofi, gbfs, gtfs, pan
from src.schemas import STOPS_COLUMNS, validate_cells, validate_stops

log = logging.getLogger("ingest")


def _gtfs_inputs(cfg: dict, offline: bool) -> list[tuple[Path, str]]:
    raw = cfg["paths"]["raw_abs"] / "gtfs"
    raw.mkdir(parents=True, exist_ok=True)
    inputs: list[tuple[Path, str]] = []
    if not offline:
        tdg = cfg["transport_data_gouv"]
        for d in pan.select_datasets(tdg["api_base"], "public-transit", tdg["gtfs_keywords"], tdg["gtfs_dataset_slugs"]):
            res = [r for r in d.get("resources", []) if str(r.get("format", "")).upper() == "GTFS"]
            if not res:
                continue
            url = res[0].get("original_url") or res[0].get("url")
            dest = raw / f"{d.get('slug', 'gtfs')}.zip"
            try:
                if not dest.exists():
                    log.info("Téléchargement GTFS: %s", d.get("title"))
                    pan.download(url, dest)
                inputs.append((dest, d.get("title", dest.stem)))
            except Exception as e:
                log.warning("GTFS %s non téléchargé: %s", d.get("title"), e)
    known = {p for p, _ in inputs}
    for z in sorted(raw.glob("*.zip")):
        if z not in known:
            inputs.append((z, z.stem))
    return inputs


def _gbfs_inputs(cfg: dict, offline: bool) -> list[tuple[str, str, str]]:
    feeds: list[tuple[str, str, str]] = []
    if offline:
        return feeds
    tdg = cfg["transport_data_gouv"]
    rules = cfg["gbfs_type_rules"]
    for d in pan.select_datasets(tdg["api_base"], "vehicles-sharing", tdg["gbfs_keywords"], tdg["gbfs_dataset_slugs"]):
        title = d.get("title", "")
        stop_type = gbfs.classify_gbfs(title, rules)
        for r in d.get("resources", []):
            if str(r.get("format", "")).lower() == "gbfs":
                feeds.append((r.get("url") or r.get("original_url"), title, stop_type))
    return feeds


def ingest_stops(cfg: dict, offline: bool, report: dict) -> gpd.GeoDataFrame | None:
    parts = []
    g = gtfs.load_all_gtfs(_gtfs_inputs(cfg, offline))
    if g is not None:
        parts.append(g)
    b = gbfs.load_all_gbfs(_gbfs_inputs(cfg, offline))
    if b is not None:
        parts.append(b)
    if not parts:
        report["warnings"].append("Aucun arrêt/station ingéré (voir docs/ingestion.md)")
        return None
    stops = pd.concat(parts, ignore_index=True)
    stops = gpd.GeoDataFrame(stops, geometry="geometry", crs=parts[0].crs)
    stops = clip_to_bbox(stops, cfg["zone"]["bbox_wgs84"])
    before = len(stops)
    stops = dedupe_close_points(stops, radius_m=15.0, by="type")
    report["stops_before_dedupe"] = before
    report["stops_after_dedupe"] = len(stops)
    report["stops_by_type"] = stops["type"].value_counts().to_dict()
    problems = validate_stops(stops)
    report["stops_problems"] = problems
    return stops[STOPS_COLUMNS].reset_index(drop=True)


def ingest_cells(cfg: dict, offline: bool, report: dict) -> gpd.GeoDataFrame | None:
    fc = cfg["filosofi"]
    local_dir = Path(fc["local_dir"])
    if not local_dir.is_absolute():
        local_dir = cfg["paths"]["raw_abs"].parent.parent / local_dir
    path = filosofi.find_local_file(local_dir)
    if path is None and fc.get("url") and not offline:
        dest = local_dir / Path(fc["url"]).name
        log.info("Téléchargement Filosofi: %s", fc["url"])
        pan.download(fc["url"], dest)
        path = filosofi.find_local_file(local_dir)
    if path is None:
        report["warnings"].append(
            f"Filosofi introuvable : déposer le fichier de {fc['page']} dans {local_dir}"
        )
        return None
    cells = filosofi.load_cells(path, cfg["zone"]["bbox_wgs84"], fc["population_column_candidates"], fc["id_column_candidates"])
    report["cells"] = len(cells)
    report["population_total"] = float(cells["pop"].sum())
    report["cells_problems"] = validate_cells(cells)
    return cells


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="config/zone.yaml")
    ap.add_argument("--only", nargs="*", choices=["stops", "gtfs", "gbfs", "cells"], help="limiter les étapes")
    ap.add_argument("--offline", action="store_true", help="n'utiliser que les fichiers de data/raw/")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    cfg = load_config(args.config)
    out = cfg["paths"]["processed_abs"]
    report: dict = {"zone": cfg["zone"]["name"], "warnings": []}
    only = set(args.only or ["stops", "cells"])
    if only & {"gtfs", "gbfs"}:
        only.add("stops")

    if "stops" in only:
        stops = ingest_stops(cfg, args.offline, report)
        if stops is not None:
            stops.to_parquet(out / "stops.parquet")
            log.info("stops.parquet : %d lignes", len(stops))
    if "cells" in only:
        cells = ingest_cells(cfg, args.offline, report)
        if cells is not None:
            cells.to_parquet(out / "cells.parquet")
            log.info("cells.parquet : %d carreaux", len(cells))

    rep_path = cfg["paths"]["interim_abs"] / "ingest_report.json"
    rep_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    log.info("Rapport : %s", rep_path)
    for w in report["warnings"]:
        log.warning(w)


if __name__ == "__main__":
    main()
