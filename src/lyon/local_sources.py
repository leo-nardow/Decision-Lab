"""Discover local datasets and produce versioned, provenance-bearing tables."""

import hashlib
import json
import logging
from pathlib import Path

import pandas as pd

from src.lyon.geography import load_boundary
from src.lyon.io import read_csv
from src.lyon.population import load_population
from src.utils.downloader import file_hash
from src.utils.storage import now, write_json

LOG = logging.getLogger(__name__)


def integrate_local(root):
    root = Path(root).resolve()
    base = root / "data" / "raw" / "local"
    registry, unique, projections = [], {}, []
    config_path = root / "data" / "metadata" / "lyon_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8-sig")) if config_path.exists() else None
    population = (root / config["population_path"]).resolve() if config else None
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".csv", ".geojson", ".gpkg", ".json"}:
            continue
        if "walking" in path.parts or path.name.endswith(".source.json"):
            continue
        digest = file_hash(path)
        row = dict(path=str(path.relative_to(root)), sha256=digest, bytes=path.stat().st_size,
                   status="disponible_non_ingere", topic="schema non reconnu",
                   vintage="non confirme", provenance="fichier local, source primaire non confirmee")
        registry.append(row)
        if digest in unique:
            row.update(status="doublon_exact_exclu", duplicate_of=unique[digest])
            continue
        unique[digest] = row["path"]
        if path.suffix.lower() == ".csv":
            frame = read_csv(path, nrows=5)
            row["columns"] = list(frame)
            lowered = {c.lower() for c in frame}
            if {"idcar_200m", "ind"} <= lowered:
                row.update(topic="population et demographie carroyage INSEE",
                           coverage="France metropolitaine", crs="EPSG:3035",
                           granularity="carreau 200 m", quality="millesime non confirme")
                row["status"] = ("integre" if path.resolve() == population
                                 else "version_non_selectionnee")
            elif {"DEP", "LIBDEP"} <= set(frame) and any(c.startswith("POP_") for c in frame):
                frame = read_csv(path)
                if frame.DEP.isna().any() or frame.DEP.duplicated().any():
                    raise ValueError(f"Departements absents/dupliques : {path}")
                years = [c for c in frame if c.startswith("POP_") and c[4:].isdigit()]
                long = frame.melt(id_vars=["DEP", "LIBDEP"], value_vars=years,
                                  var_name="year", value_name="population_source_value")
                long["year"] = long.year.str[4:].astype(int)
                long["population_source_value"] = pd.to_numeric(long.population_source_value, errors="raise")
                if (long.population_source_value.isna().any() or
                    long.population_source_value.lt(0).any()):
                    raise ValueError(f"Projection demographique invalide : {path}")
                long["source_path"], long["source_sha256"] = row["path"], digest
                long["unit"] = "unite non confirmee dans le fichier"
                long["scenario"] = "central selon le nom du fichier, provenance a confirmer"
                long["usage"] = "contexte departemental uniquement; aucune desagregation sur Lyon"
                projections.append(long)
                row.update(topic="projections demographiques, scenario central",
                           coverage="101 departements", crs="sans objet, code departement",
                           granularity="departement et annee", status="integre_contexte",
                           rows=len(frame), years=f"{min(long.year)}-{max(long.year)}",
                           quality="unite et publication primaire non confirmees")
        elif path.suffix.lower() == ".geojson":
            row.update(topic="contour geographique", status="integre" if config and
                       path.resolve() == (root / config["boundary_path"]).resolve()
                       else "disponible_non_ingere", crs="EPSG:4326 selon GeoJSON")
        if row["status"] == "disponible_non_ingere":
            LOG.warning("Source locale non integree automatiquement : %s (%s)", path, row["topic"])
    fingerprint = hashlib.sha256(json.dumps(
        {"sources": [(r["path"], r["sha256"]) for r in registry], "config": config},
        sort_keys=True).encode()).hexdigest()
    output = root / "data" / "processed" / "local_sources" / fingerprint
    output.mkdir(parents=True, exist_ok=True)
    if projections:
        pd.concat(projections, ignore_index=True).to_csv(output / "department_projections.csv", index=False)
    if population and population.exists() and not (output / "population_cells.geojson").exists():
        cells = load_population(population, load_boundary(root / config["boundary_path"]),
                                vintage=config["population_vintage"], source=config["population_source"])
        cells.to_crs(4326).to_file(output / "population_cells.geojson", driver="GeoJSON")
        cells.drop(columns="geometry").to_csv(output / "population_cells.csv", index=False)
    pd.DataFrame(registry).to_csv(output / "sources.csv", index=False)
    manifest = dict(generated_at=now(), schema_version=1, fingerprint=fingerprint,
                    output=str(output.relative_to(root)), sources=registry)
    write_json(output / "manifest.json", manifest)
    write_json(root / "data" / "metadata" / "local_sources_latest.json", manifest)
    return manifest


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    print(json.dumps(integrate_local(parser.parse_args().root), ensure_ascii=True, indent=2))
