"""Presentation and local run lookup only; ingestion remains in src.main."""

import json
import re
from pathlib import Path

import pandas as pd

from src.utils.storage import TABLES, read_csv

NUMERIC_COLUMNS = {
    "latitude", "longitude", "capacity", "vehicles_available", "docks_available",
    "is_citiz", "is_installed", "is_renting", "is_returning", "is_reserved", "is_disabled",
}
FORMAT_TABLES = {
    "gtfs": ("mobility_stations", "mobility_routes"),
    "gbfs": ("mobility_stations", "mobility_station_status", "mobility_vehicles"),
}


def read_frame(path, nrows=None, normalized=False):
    frame = pd.read_csv(
        path, encoding="utf-8-sig", dtype="string",
        keep_default_na=False, na_values=[""], nrows=nrows,
    )
    if normalized:
        for column in NUMERIC_COLUMNS & set(frame.columns):
            frame[column] = pd.to_numeric(frame[column], errors="raise").astype(
                "Float64" if column in ("latitude", "longitude") else "Int64"
            )
    return frame


def load_run(data_dir, run_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError(f"Identifiant de run invalide: {run_id!r}")
    data_dir = Path(data_dir).resolve()
    path = data_dir / "metadata" / "runs" / run_id / "summary.json"
    if not path.is_file():
        raise FileNotFoundError(f"Run termine introuvable: {path}")
    summary = json.loads(path.read_text(encoding="utf-8"))
    summary["normalized_directory"] = str(data_dir / "processed" / "normalized" / run_id)
    summary["report"] = str(path.parent / "ingestion_report.csv")
    summary["gbfs_feeds"] = str(path.parent / "gbfs_feeds.csv")
    return summary


def latest_run(data_dir, source_format):
    if source_format not in FORMAT_TABLES:
        raise ValueError(f"Format inconnu: {source_format}")
    data_dir = Path(data_dir)
    paths = sorted((data_dir / "metadata" / "runs").glob("*/summary.json"), reverse=True)
    for path in paths:
        summary = load_run(data_dir, path.parent.name)
        reports = read_csv(summary["report"])
        if any(
            row["format"] == source_format and row["status"] in ("success", "partial")
            for row in reports
        ):
            return summary
    return None


def load_catalogue(data_dir):
    data_dir = Path(data_dir)
    candidates = list((data_dir / "metadata" / "runs").glob("*/catalogue.json"))
    candidates += list(
        (data_dir / "metadata" / "notebooks" / "discovery").glob("*/catalogue.json")
    )
    candidates.append(data_dir / "metadata" / "catalogue.json")
    for path in sorted(
        (path for path in candidates if path.is_file()),
        key=lambda path: path.stat().st_mtime, reverse=True,
    ):
        catalogue = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(catalogue, list):
            raise ValueError(f"Catalogue local invalide: {path}")
        return catalogue, path
    raise FileNotFoundError("Aucun catalogue local. Activer ONLINE dans 01_discovery.ipynb.")


def load_tables(summary):
    root = Path(summary["normalized_directory"])
    return {
        name: read_frame(root / (name + ".csv"), normalized=True) for name in TABLES
    }


def exploration_tables(data_dir, runs):
    """Select one snapshot per format, never concatenate all historical runs."""
    frames = {name: [] for name in TABLES}
    for source_format, run_id in runs.items():
        if source_format not in FORMAT_TABLES:
            raise ValueError(f"Format inconnu: {source_format}")
        summary = load_run(data_dir, run_id)
        for name in FORMAT_TABLES[source_format]:
            frame = read_frame(
                Path(summary["normalized_directory"]) / (name + ".csv"), normalized=True
            )
            if name == "mobility_stations":
                frame = frame.loc[frame["source_format"].str.lower() == source_format].copy()
            frame["ingestion_run_id"] = run_id
            frames[name].append(frame)
    return {
        name: pd.concat(parts, ignore_index=True) if parts
        else pd.DataFrame(columns=TABLES[name] + ["ingestion_run_id"])
        for name, parts in frames.items()
    }


def source_preview(summary, filenames, source_format, nrows=5):
    reports = read_frame(summary["report"])
    reports = reports.loc[
        reports["format"].eq(source_format) & reports["status"].isin(["success", "partial"])
    ]
    previews = {}
    for filename in filenames:
        parts = []
        for row in reports.itertuples(index=False):
            path = Path(row.output_path) / filename
            if path.is_file():
                parts.append(read_frame(path, nrows=nrows))
        if parts:
            previews[filename] = pd.concat(parts, ignore_index=True).head(nrows)
    return previews
