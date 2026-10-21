"""Targeted, cached Lyon acquisition using the existing ETL resource boundary."""

import argparse
import json
import logging
import shutil
from pathlib import Path

from src.lyon.sources import source_registry, write_sources_report
from src.main import FEED_FIELDS, ISSUE_FIELDS, REPORT_FIELDS, aggregate, parser, process_resource
from src.utils.downloader import Downloader, file_hash
from src.utils.storage import now, write_csv, write_json

LOG = logging.getLogger(__name__)


def valid_cache(result):
    hashes = {**result.get("output_hashes", {}), **result.get("raw_hashes", {})}
    return bool(hashes) and all(Path(p).is_file() and file_hash(p) == digest
                                for p, digest in hashes.items())


def ingest_lyon(root, refresh=False, keys=None):
    root = Path(root).resolve()
    data = root / "data"
    metadata = data / "metadata" / "lyon_ingestion"
    latest_path = metadata / "latest.json"
    previous = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
    previous_results = previous.get("results", {})
    sources = source_registry()
    if keys is not None and set(keys) - {s["key"] for s in sources}:
        raise ValueError("Sources inconnues : " + str(set(keys) - {s["key"] for s in sources}))
    write_sources_report(root / "docs" / "lyon_mobility_sources.md", sources)
    run_id = "lyon_" + now().replace(":", "").replace(".", "").replace("+", "_")
    run_dir = data / "metadata" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    downloader = Downloader(data, run_id, timeout=60, retries=1, interval=0.5,
                            max_bytes=268_435_456)
    args = parser().parse_args([])
    args.output, args.max_uncompressed_mb = data, 2048
    results = {}
    new_etl = []
    for source in sources:
        key = source["key"]
        cached = previous_results.get(key)
        selected = keys is None or key in keys
        if cached and (cached["source"]["url"] != source["url"] or
                       cached["source"]["dataset_id"] != source["dataset_id"]):
            cached = None
        if cached is None and (not refresh or not selected):
            attempts = sorted((metadata / "runs").glob(f"*/{key}.json"), reverse=True)
            for attempt in attempts:
                try:
                    candidate = json.loads(attempt.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    LOG.warning("Metadonnees de cache illisibles : %s", attempt, exc_info=True)
                    continue
                if (candidate["source"]["url"] == source["url"] and
                        candidate["source"]["dataset_id"] == source["dataset_id"] and valid_cache(candidate)):
                    cached = candidate
                    LOG.info("Reprise des fichiers deja acquis : %s", key)
                    break
        if cached and (not refresh or not selected) and valid_cache(cached):
            cached["cache_used"] = True
            results[key] = cached
            source.update(status="cache valide", availability="fichiers locaux SHA-256 valides")
            continue
        if not selected:
            source.update(status="non selectionne", availability="non collecte")
            continue
        LOG.info("Collecte ciblee : %s", source["title"])
        try:
            if source["format"] in ("gtfs", "gbfs"):
                dataset = {"id": source["dataset_id"], "title": source["title"],
                           "licence": source["licence"], "publisher": {"name": source["operator"]}}
                resource = {
                    "id": "lyon-public-" + key, "format": source["format"],
                    "url": source["url"], "original_url": source["url"],
                    "updated": "2022-04-15" if key == "tcl" else None,
                }
                result = process_resource(dataset, resource, args, downloader, run_id, run_dir)
                if result["report"]["status"] == "failed":
                    raise ValueError(result["report"]["error"])
                result["source"] = source.copy()
                raw_paths = {f["raw_path"]: f["sha256"] for f in result.get("feeds", [])}
                result["raw_hashes"] = raw_paths
                new_etl.append(result)
            else:
                download = downloader.download(source["url"], refresh=refresh)
                document = json.loads(Path(download.path).read_text(encoding="utf-8-sig"))
                if document.get("type") != "FeatureCollection":
                    raise ValueError("FeatureCollection GeoJSON attendue.")
                total = document.get("totalFeatures", document.get("numberMatched"))
                if total not in (None, "unknown") and int(total) != len(document["features"]):
                    raise ValueError(f"Reponse WFS tronquee : {len(document['features'])}/{total}")
                destination = data / "raw" / "lyon" / key / (download.sha256 + ".geojson")
                destination.parent.mkdir(parents=True, exist_ok=True)
                if not destination.exists():
                    shutil.copy2(download.path, destination)
                result = {
                    "source": source.copy(), "document_path": str(destination),
                    "retrieved_at": download.retrieved_at, "source_updated": download.last_modified,
                    "output_hashes": {str(destination): download.sha256},
                    "raw_hashes": {}, "report": {"status": "success", "source_url": source["url"]},
                }
            source["status"] = result["report"]["status"]
            result["source"]["status"] = source["status"]
            results[key] = result
        except (OSError, ValueError, RuntimeError) as error:
            # Acquisition boundary: failure is explicit and never converted to a zero.
            LOG.exception("Source lyonnaise non integree : %s", key)
            source.update(status="echec", availability="indisponible", error=str(error))
            results[key] = {"source": source.copy(), "report": {"status": "failed", "error": str(error)}}
        write_json(metadata / "runs" / run_id / f"{key}.json", results[key])
    if new_etl:
        normalized = data / "processed" / "normalized" / run_id
        aggregate(new_etl, normalized)
        write_csv(run_dir / "ingestion_report.csv", [r["report"] for r in new_etl], REPORT_FIELDS)
        write_csv(run_dir / "gbfs_feeds.csv", [f for r in new_etl for f in r.get("feeds", [])], FEED_FIELDS)
        write_csv(run_dir / "issues.csv", [i for r in new_etl for i in r.get("issues", [])], ISSUE_FIELDS)
        write_json(run_dir / "summary.json", {
            "run_id": run_id, "finished_at": now(), "normalized_directory": str(normalized),
            "report": str(run_dir / "ingestion_report.csv"),
            "gbfs_feeds": str(run_dir / "gbfs_feeds.csv"),
            "note": "Collecte ciblee par src.lyon.ingestion ; pipeline original reutilise.",
        })
    manifest = {"run_id": run_id, "finished_at": now(), "results": results}
    from src.lyon.integration import build_consolidated
    consolidated = build_consolidated(root, manifest)
    manifest["consolidated"] = str(consolidated)
    from src.lyon.local_sources import integrate_local
    manifest["local_sources"] = integrate_local(root)["output"]
    write_json(metadata / "runs" / run_id / "manifest.json", manifest)
    write_json(latest_path, manifest)
    for source in sources:
        result = results.get(source["key"], {})
        source.update(
            status=result.get("source", {}).get("status", source["status"]),
            local_objects=result.get("local_objects", "indisponible"),
            source_updated=result.get("source_updated") or source["temporal"],
            collected_at=result.get("retrieved_at") or result.get("report", {}).get("retrieved_at"),
        )
    write_sources_report(root / "docs" / "lyon_mobility_sources.md", sources)
    return manifest


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--refresh", action="store_true")
    cli.add_argument("--source", action="append", choices=[s["key"] for s in source_registry()])
    cli.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = cli.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    manifest = ingest_lyon(args.root, args.refresh, args.source)
    for key, result in manifest["results"].items():
        print(key, result["report"]["status"], result.get("local_objects", "indisponible"))
    if any(r["report"]["status"] == "failed" for r in manifest["results"].values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
